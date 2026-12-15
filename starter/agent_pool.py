"""Run one locked setup or scheduled pass on an available agent connection.

The caller holds its pass lock across all attempts. Only a provider's refusal
before work starts permits replaying the brief on another connection. A
specialist pass can run beside a manager pass, so a recorded reset is merged
into the file's current contents under its own lock.
"""
from contextlib import ExitStack
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

sys.dont_write_bytecode = True  # the harness is read-only data: a compiled file in it reads as a change
sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent_limits import usage_refusal
from attempt_usage import UsageRecord

EXHAUSTED = 76
CODEX_MODEL = "gpt-6.3-astra"
HOME_KEY = {"claude": "CLAUDE_CONFIG_DIR", "codex": "CODEX_HOME"}
# --only: every model Claude Code can pick for itself (main loop, background and small tasks, sub-agents) is the named
# model, and its advisor and refusal fallback are off. A full model ID only: an alias can name another model later.
ONLY_MODEL = re.compile(r"claude-[a-z]+(?:-[0-9]+)+")
ONLY_MODEL_VARS = ("ANTHROPIC_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL",
                   "ANTHROPIC_DEFAULT_HAIKU_MODEL", "ANTHROPIC_SMALL_FAST_MODEL", "CLAUDE_CODE_SUBAGENT_MODEL")
ONLY_SWITCHES = {"CLAUDE_CODE_DISABLE_ADVISOR_TOOL": "1", "CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK": "1"}
DRAIN_SECONDS = 5


def connections(config):
    agents = config["agent"]
    legacy = isinstance(agents, dict)
    if legacy:
        agents = [agents]
    if not isinstance(agents, list) or not agents:
        raise ValueError("expected one or more agent connections")
    # Older settings can list Claude first. Keep each provider's home order.
    for agent in sorted(agents, key=lambda entry: entry["kind"] != "codex"):
        kind = agent["kind"]
        home = agent.get("home") or (config["env"].get(HOME_KEY[kind], "") if legacy else "")
        model = agent.get("model", "")
        if not legacy and (not os.path.isabs(home) or not isinstance(model, str) or not model.strip()):
            raise ValueError("each connection needs an absolute home and a model")
        # A harness update can retain settings written by the old setup host.
        # Only its sealed Codex homes carried this default as an explicit model.
        if (kind == "codex" and model == "gpt-6.2-astra" and agent.get("auth")
                and Path(home).parent == Path(config["folder"]) / ".seal"):
            model = CODEX_MODEL
        yield agent, kind, home, model


def read_limits(path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return {}


def save_limit(path, key, reset, now):
    with path.with_name(path.name + ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        limits = {k: until for k, until in read_limits(path).items() if until > now}
        limits[key] = reset
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as out:
            try:
                json.dump(limits, out)
                out.flush()
                os.replace(out.name, path)
            finally:
                Path(out.name).unlink(missing_ok=True)


def setup_command(kind, binary, model, desktop=False):
    option = ["--model", model] if model else []
    if desktop:
        if kind == "claude":
            return [binary, "-p", *option, "--permission-mode", "dontAsk", "--strict-mcp-config",
                    "--settings", '{"disableClaudeAiConnectors":true,"syncClaudeAiPlugins":false}',
                    "--output-format", "stream-json", "--verbose"]
        return [binary, "exec", *option, "--disable", "apps", "--json", "--skip-git-repo-check", "-"]
    if kind == "claude":
        return [binary, "-p", *option, "--strict-mcp-config", "--settings",
                '{"disableClaudeAiConnectors":true,"syncClaudeAiPlugins":false}',
                "--permission-mode", "bypassPermissions", "--output-format", "stream-json", "--verbose"]
    return [binary, "exec", "--disable", "apps", "--model", model or CODEX_MODEL, "--json", "--skip-git-repo-check",
            "--sandbox", "danger-full-access", "-c", "approval_policy=never", "-"]


def attempt_log(prefix, kind):
    # Preserve each attempt, setup's as well as a pass's, including two refusals from different homes of the same provider.
    try:
        return open(f"{prefix}-{kind}.log", "xb")
    except FileExistsError:
        return tempfile.NamedTemporaryFile(prefix=prefix.name + "-", suffix=f"-{kind}.log",
                                           dir=prefix.parent, mode="wb", delete=False)


def run(settings, prefix, command, only=None):
    config = json.loads(settings.read_text())
    if only:
        only = named_connection(config, *only)
    path = Path(config["folder"]) / "passes" / ".agent-limits.json"
    prompt = sys.stdin.buffer.read()
    scope = json.loads(os.environ.pop("RER_COMPANY_WORK", "") or "{}")
    # Event specialists and assigned steps share tool ownership. Lock in one order, before
    # reading limits, and release automatically on exit or Stop. The manager yields to its
    # helpers by returning from the pool before dispatch.
    with ExitStack() as locks:
        for tool in sorted(set(scope.get("tools", []))):
            name = hashlib.sha256(tool.encode()).hexdigest()
            lock = locks.enter_context(path.with_name(".tool-" + name).open("a"))
            fcntl.flock(lock, fcntl.LOCK_EX)
        if only:
            return invoke_only(config, path, prefix, command, prompt, *only)
        return invoke(config, path, prefix, command, prompt)


def attempt_env(agent, kind, home, model, command):
    env = os.environ.copy()
    env.pop("RER_STARTER_SETTINGS", None)
    env.pop("RER_AGENT_ONLY", None)
    if home:
        for var in HOME_KEY.values():
            env.pop(var, None)
        env[HOME_KEY[kind]] = home
    if kind == "codex" and env.get("STARTER_SEALED"):
        # Codex syncs macOS preferences at start through an agent the seal closes; this has CoreFoundation read the
        # files itself, under the seal's own file rules.
        env["__CFPREFERENCES_AVOID_DAEMON"] = "1"
    binary = agent.get("bin") or shutil.which(kind, path=env["PATH"])
    if not binary or not os.path.isabs(binary):
        raise ValueError("agent binary must resolve to an absolute path")
    # rer attributes replies to this attempt. Only the scheduled wrapper needs the launch details.
    env["RER_AGENT_KIND"] = kind
    if command:
        env.update(RER_AGENT_BIN=binary, RER_AGENT_MODEL=model)
    else:
        env.pop("RER_AGENT_BIN", None)
        env.pop("RER_AGENT_MODEL", None)
    return binary, env


def invoke(config, path, prefix, command, prompt):
    limits = read_limits(path)
    for agent, kind, home, model in connections(config):
        key = kind + ":" + home
        if limits.get(key, 0) > time.time():
            continue
        binary, env = attempt_env(agent, kind, home, model, command)
        with attempt_log(prefix, kind) as log:
            result = subprocess.run(command or setup_command(kind, binary, model, config.get("desktop") is True),
                                    input=prompt, stdout=log, stderr=subprocess.STDOUT, env=env)
            if result.returncode == 0:
                return 0
            if result.returncode < 0:
                return 128 - result.returncode
            now = time.time()
            refusal = usage_refusal(kind, Path(log.name), now)
        if refusal is None:
            return result.returncode
        reset, before_work = refusal
        save_limit(path, key, reset, now)
        if not before_work:
            return result.returncode
    return EXHAUSTED


class Ineligible(ValueError):
    pass


def named_connection(config, kind, home, model):
    """The one saved connection --only names, exactly as saved. No other connection is a candidate."""
    if kind != "claude" or not os.path.isabs(home) or not ONLY_MODEL.fullmatch(model):
        raise Ineligible("name a claude connection by its absolute home and a full model ID")
    if config.get("desktop") is True or os.environ.get("RER_DESKTOP_AGENT") == "1":
        raise Ineligible("a desktop connection loads the user's own settings")
    at_home = [entry for entry in connections(config) if entry[2] == home]
    if len(at_home) != 1 or at_home[0][1:] != (kind, home, model):
        raise Ineligible("the home is not saved exactly once as this kind and model")
    return at_home[0]


def invoke_only(config, path, prefix, command, prompt, agent, kind, home, model):
    """One attempt on the named connection: no fallback, no other connection, no retry. Its usage finding is written
    beside its log, from the CLI's own output pipe, once the attempt has ended, and the finding's SHA-256 is printed on
    the pool's stdout (the CLI never holds it), so the caller can tell the file it reads is the one written here."""
    key = kind + ":" + home
    if read_limits(path).get(key, 0) > time.time():
        return EXHAUSTED
    binary, env = attempt_env(agent, kind, home, model, command)
    env.update({var: model for var in ONLY_MODEL_VARS}, **ONLY_SWITCHES, RER_AGENT_ONLY=model)
    log_path = Path(f"{prefix}-{kind}.log")
    usage_path = Path(f"{prefix}-{kind}.usage.json")
    if usage_path.exists() or usage_path.is_symlink():
        raise ValueError("this attempt's usage finding already exists")
    record, guard, caught, child = UsageRecord(model), threading.Lock(), [], []

    def forward(signum, _frame):
        caught.append(signum)
        for proc in child:
            try:
                proc.send_signal(signum)
            except ProcessLookupError:
                pass

    for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(signum, forward)
    with log_path.open("xb") as log:
        if caught:  # Stop reached the pool before the CLI started: it never starts
            return 128 + caught[0]
        proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
        child.append(proc)
        if caught:
            forward(caught[-1], None)
        open_pipe = [True]

        def pump():
            for chunk in iter(lambda: proc.stdout.read1(1 << 16), b""):
                with guard:
                    if not open_pipe[0]:
                        return
                    log.write(chunk)
                    log.flush()
                    record.feed(chunk)

        def feed():
            try:
                proc.stdin.write(prompt)
                proc.stdin.close()
            except OSError:
                pass

        threads = [threading.Thread(target=pump, daemon=True), threading.Thread(target=feed, daemon=True)]
        for thread in threads:
            thread.start()
        code = proc.wait()
        threads[0].join(DRAIN_SECONDS)
        with guard:
            open_pipe[0] = False
            held_open = threads[0].is_alive()
            found = record.finding(exit_code=code if code >= 0 else None,
                                   signal=signal.Signals(-code).name if code < 0 else None, held_open=held_open,
                                   interrupted_by=signal.Signals(caught[0]).name if caught else None)
    data = json.dumps(found, sort_keys=True).encode()
    try:
        with usage_path.open("xb") as out:
            out.write(data)
    except FileExistsError:
        pass  # made by the pass during the run: the printed digest makes the caller read it as a mismatch
    print(hashlib.sha256(data).hexdigest(), flush=True)
    if caught:
        return 128 + caught[0]
    if code == 0:
        return 0
    if code < 0:
        return 128 - code
    now = time.time()
    refusal = usage_refusal(kind, log_path, now)
    if refusal is None:
        return code
    reset, before_work = refusal
    save_limit(path, key, reset, now)
    return EXHAUSTED if before_work else code


if __name__ == "__main__":
    os.umask(0o077)
    settings, prefix, mode, *command = sys.argv[1:]
    only = None
    if mode == "--only" and len(command) > 4 and command[3] == "--":
        only, mode, command = command[:3], "--", command[4:]
    if not ((mode == "--setup" and not command) or (mode == "--" and command)):
        sys.exit("agent_pool.py SETTINGS LOG_PREFIX (--setup | [--only claude HOME MODEL] -- COMMAND...)")
    try:
        sys.exit(run(Path(settings), Path(prefix), command or None, only))
    except Ineligible as error:
        sys.exit(f"The starter will not run the named connection alone: {error}.")
    except (KeyError, TypeError, OSError, ValueError):
        sys.exit("The starter could not load or run its configured agent connection.")
