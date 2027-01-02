"""Run one locked setup or scheduled session on an available agent connection.

The caller holds its lock across all attempts. Only a refusal before work starts permits replaying the brief: a
provider's usage limit moves it to the next connection, and a route's model or effort the connection refused moves it to
that connection's own model (routes.py). A connection nobody is signed in to is passed over the same way, and tried
again by every later session. A session its limit or an ended sign-in cut in the middle goes on at once on the next
connection, told to read the cut attempt's log first; with no connection left, the next session is told, and the
starter starts it once one has room (main.mjs). Specialists run
beside a manager, so a recorded reset is merged into the file's current contents under its own lock. RER_SESSION_MODE
(manager) selects the route, and RER_SESSION_SEAT (manager or specialist) whose cut work a session goes on with.
"""
from datetime import datetime, timezone
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True  # the harness is read-only data: a compiled file in it reads as a change
sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent_limits import no_work, signed_out, usage_refusal
import codex_access
import routes
import transcripts

EXHAUSTED = 76
SIGNED_OUT = 79
CUT_SHORT = 80
READ_ONLY = 81
CODEX_MODEL = "gpt-6.3-astra"
HOME_KEY = {"claude": "CLAUDE_CONFIG_DIR", "codex": "CODEX_HOME"}
TOOL_LIFE = Path(__file__).resolve().parent.parent / "skills" / "manage-on-schedule" / "tool-life"
# These two reach any other Claude session open on this computer, the person's own included. The company's sessions stay apart.
OTHER_SESSIONS = ["SendMessage", "ListAgents"]
# tool-life names tool-bash as the CLI's shell in its env; a CLAUDE_CODE_SHELL in a settings file the setup CLI loads (user,
# project, local) would replace it. The CLI's own --settings outrank those files, so the shell is named there too.
SETUP_SETTINGS = json.dumps({"disableClaudeAiConnectors": True, "syncClaudeAiPlugins": False,
                             "env": {"CLAUDE_CODE_SHELL": str(TOOL_LIFE.parent / "tool-bash")},
                             "permissions": {"deny": OTHER_SESSIONS}}, separators=(",", ":"))


# A desktop session asks nobody (dontAsk), so what is not allowed here is refused. These are what the owner's Connect approval
# covers; the person's own deny rules in Claude's settings outrank them, and a scheduled session also runs under the pass guard.
DESKTOP_ALLOW = ["Bash", "Read", "Glob", "Grep", "Edit", "Write", "NotebookEdit", "WebFetch", "WebSearch", "Agent", "Skill"]
# A desktop's plan is the person's own, often a small one, and every session pays again for what it is told at its start. So the
# CLI leaves out what is not allowed there anyway or works past the starter (its own schedules and worktrees), and its bundled
# skills; the person's own skills stay. Its cache is kept five minutes, not an hour: an hour costs 8 dollars a million tokens
# to write against 5, and pays only where a session waits longer than five minutes at a time. CLAUDE_CODE_PROMPT_CACHE_TTL=1h
# in the settings' env goes over it.
DESKTOP_UNUSED = ["Workflow", "CronCreate", "CronDelete", "CronList", "RemoteTrigger", "ScheduleWakeup", "EnterWorktree",
                  "ExitWorktree", "ReportFindings", "PushNotification", "ShareOnboardingGuide", "SavePlugin", "PublishPlugin"]
DESKTOP_SETTINGS = {"permissions": {"allow": DESKTOP_ALLOW, "deny": OTHER_SESSIONS + DESKTOP_UNUSED},
                    "promptCacheTtl": "5m", "disableBundledSkills": True}


def session_settings(config, mode):
    if config.get("desktop") is True:
        return DESKTOP_SETTINGS
    # A session for messages is over within minutes: the hour's cache would never pay.
    return {"promptCacheTtl": "5m"} if mode == "messages" else {}


def connections(config, mode=""):
    agents = config["agent"]
    legacy = isinstance(agents, dict)
    if legacy:
        agents = [agents]
    if not isinstance(agents, list) or not agents:
        raise ValueError("expected one or more agent connections")
    # Older settings can list Claude first. Keep each provider's home order.
    first = routes.order(mode)
    for agent in sorted(agents, key=lambda entry: first(entry["kind"])):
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


def setup_command(kind, binary, model, folder, desktop=False, effort=None, env=None, told=None):
    option = ["--model", model] if model else []
    if effort and kind == "claude":
        option += ["--effort", effort]
    # A Claude setup session runs under the same lifeline as a scheduled one: what its Bash tool shells leave behind
    # ends with it.
    life = [str(TOOL_LIFE), str(folder)]
    if desktop:
        if kind == "claude":
            return [*life, binary, "-p", *option, "--permission-mode", "dontAsk", "--strict-mcp-config",
                    "--settings", json.dumps({**json.loads(SETUP_SETTINGS), **DESKTOP_SETTINGS}),
                    "--output-format", "stream-json", "--verbose"]
        return [binary, "exec", *option, *codex_access.access(binary, str(folder), env=env, told=told), "--disable", "apps", "--json",
                "--skip-git-repo-check", "-"]
    if kind == "claude":
        return [*life, binary, "-p", *option, "--strict-mcp-config", "--settings",
                SETUP_SETTINGS,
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


def note_route(folder, prefix, mode, kind, model, effort, note, ran=None):
    """The route a session asked for and the model the CLI reported it ran, beside any substitution, so no downgrade is
    silent."""
    row = {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "session": prefix.name, "mode": mode,
           "kind": kind, "model": model or "connection default", "effort": effort or "connection default"}
    if ran:
        row["ran"] = ran
    if note:
        row["note"] = note
    try:
        with (folder / "passes" / "routes.log").open("a", encoding="utf-8") as log:
            print(json.dumps(row), file=log)
    except OSError:
        pass


def run(settings, prefix, command):
    config = json.loads(settings.read_text())
    path = Path(config["folder"]) / "passes" / ".agent-limits.json"
    transcripts.clear(path.parent)
    prompt = sys.stdin.buffer.read()
    mode = os.environ.pop("RER_SESSION_MODE", "")
    return invoke(config, path, prefix, command, prompt, mode)


def tries(mode, kind, model, command):
    """The route for this session on this connection, then the connection's own model if the route is refused before
    work. Setup keeps the connection's own model."""
    if not command:
        return [(model, routes.choose("setup", kind)[1], None)]
    wanted, effort = routes.choose(mode, kind)
    wanted = wanted or model
    return [(wanted, effort, None)] if wanted == model else [(wanted, effort, None), (model, effort, None)]


CUT = """

An earlier session doing this work was cut off in the middle, by its plan's usage limit or an ended sign-in, at {at}. What it did
is in {logs}: one JSON event a line, the last steps at the end. Read that first, and look at what it left: files, branches, drafts, and what is already in the
Business and the tools. Go on from there. Repeat nothing that was done, above all nothing that was sent, posted or asked."""


def read_cut(path):
    """What was cut in the middle and no session has finished since: when, and each attempt's log. Else None."""
    try:
        cut = json.loads(path.read_text())
        return {"at": str(cut["at"]), "logs": [str(log) for log in cut["logs"]]}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def invoke(config, path, prefix, command, prompt, mode=""):
    limits = read_limits(path)
    folder = Path(config["folder"])
    # Setup, the manager and a specialist beside it each go on with their own cut work, never with each other's.
    seat = os.environ.pop("RER_SESSION_SEAT", "manager") if command else "setup"
    cut_file = path.with_name(f".cut-{seat}.json")
    cut, cut_short, nobody = read_cut(cut_file), False, False
    for agent, kind, home, model in connections(config, mode):
        key = kind + ":" + home
        if limits.get(key, 0) > time.time():
            continue
        env = os.environ.copy()
        env.pop("RER_STARTER_SETTINGS", None)
        if home:
            for var in HOME_KEY.values():
                env.pop(var, None)
            env[HOME_KEY[kind]] = home
        if kind == "codex" and env.get("STARTER_SEALED"):
            # Codex syncs macOS preferences at start through an agent the seal closes; this has CoreFoundation read the
            # files itself, under the seal's own file rules.
            env["__CFPREFERENCES_AVOID_DAEMON"] = "1"
        if kind == "codex" and config.get("desktop") is True and sys.platform == "darwin":
            # Codex's sandbox opens the Mac's own temporary folder, where mktemp writes, only when TMPDIR names it.
            env.setdefault("TMPDIR", os.confstr(65537))  # _CS_DARWIN_USER_TEMP_DIR
        binary = agent.get("bin") or shutil.which(kind, path=env["PATH"])
        if not binary or not os.path.isabs(binary):
            raise ValueError("agent binary must resolve to an absolute path")
        # rer attributes replies to this attempt. Only the scheduled wrapper needs the launch details.
        env["RER_AGENT_KIND"] = kind
        note_cut = CUT.format(at=cut["at"], logs=" and ".join(cut["logs"])).encode() if cut else b""
        candidates = tries(mode, kind, model, command)
        for index, (use_model, effort, note) in enumerate(candidates):
            if command:
                env.update(RER_AGENT_BIN=binary, RER_AGENT_MODEL=use_model or "", RER_AGENT_EFFORT=effort or "",
                           RER_AGENT_SETTINGS=json.dumps(session_settings(config, mode)))
                note_route(folder, prefix, mode, kind, use_model, effort, note)
            else:
                for name in ("RER_AGENT_BIN", "RER_AGENT_MODEL", "RER_AGENT_EFFORT", "RER_AGENT_SETTINGS"):
                    env.pop(name, None)
            with attempt_log(prefix, kind) as log:
                told = {}
                run = command or setup_command(kind, binary, model, folder, config.get("desktop") is True, effort, env, told)
                result = subprocess.run(run, input=prompt + note_cut, stdout=log, stderr=subprocess.STDOUT, env=env)
                if command:
                    note_route(folder, prefix, mode, kind, use_model, effort, f"exit {result.returncode}",
                               routes.ran_model(Path(log.name)))
                if result.returncode == 0:
                    cut_file.unlink(missing_ok=True)
                    return READ_ONLY if told.get("read_only") and codex_access.refused_read_only(log.name, folder) else 0
                if result.returncode < 0:
                    return 128 - result.returncode
                now = time.time()
                refusal = usage_refusal(kind, Path(log.name), now)
                out = refusal is None and signed_out(kind, Path(log.name))
                unstarted = refusal is None and no_work(kind, Path(log.name))
            if unstarted and not out and index + 1 < len(candidates):
                note_route(folder, prefix, mode, kind, use_model, effort, "refused before any work; replaying on the connection's own model")
                continue
            break
        if out:
            nobody, before_work = True, unstarted
            if command:
                note_route(folder, prefix, mode, kind, use_model, effort, "signed out: passed over until somebody signs in to it again")
        elif refusal is None:
            # That code is this file's alone to give.
            return 1 if not command and result.returncode == READ_ONLY else result.returncode
        else:
            reset, before_work = refusal
            save_limit(path, key, reset, now)
            cut_short = cut_short or not before_work
        if not before_work:
            cut = {"at": datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "logs": [*(cut["logs"] if cut else []), log.name][-4:]}
            cut_file.write_text(json.dumps(cut))
    # No connection is left. A session that had begun its work is closed as stopped, not as unstarted, and none of these is a
    # failure of the helper (main.mjs).
    return CUT_SHORT if cut_short else SIGNED_OUT if nobody else EXHAUSTED


GRACE = 15.0  # the starter's own grace for a group (processes.mjs)


def end_own_group(starter):
    """Setup's leader keeps the setup lock (processes.mjs) until it ends, with or without its starter, so it ends last: what
    the agent left in this group gets TERM and up to GRACE seconds first. Only its own group, by kill(0, ...), and only as its
    leader. A member still there after GRACE is left to the starter's SIGKILL, as before; with the starter gone (this
    process has another parent now) the leader sends it, and ends with its group."""
    if os.getpgrp() != os.getpid():
        return
    spec = importlib.util.spec_from_file_location("tool_keeper", TOOL_LIFE.parent / "tool-keeper.py")
    keeper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(keeper)
    if keeper.others() is not True:
        return
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    os.kill(0, signal.SIGTERM)
    deadline = time.monotonic() + GRACE
    while time.monotonic() < deadline and keeper.others() is True:
        time.sleep(0.05)
    if keeper.others() is True and os.getppid() != starter:
        os.kill(0, signal.SIGKILL)


if __name__ == "__main__":
    os.umask(0o077)
    starter = os.getppid()
    settings, prefix, mode, *command = sys.argv[1:]
    if not ((mode == "--setup" and not command) or (mode == "--" and command)):
        sys.exit("agent_pool.py SETTINGS LOG_PREFIX (--setup | -- COMMAND...)")
    try:
        sys.exit(run(Path(settings), Path(prefix), command or None))
    except (KeyError, TypeError, OSError, ValueError):
        sys.exit("The starter could not load or run its configured agent connection.")
    finally:
        if mode == "--setup":
            end_own_group(starter)
