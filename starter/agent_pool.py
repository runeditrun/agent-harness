"""Run one locked setup or scheduled pass on an available agent connection.

The caller holds passes/.lock across all attempts. Only a provider's refusal
before work starts permits replaying the brief on another connection.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent_limits import usage_refusal

EXHAUSTED = 76
HOME_KEY = {"claude": "CLAUDE_CONFIG_DIR", "codex": "CODEX_HOME"}


def connections(config):
    agents = config["agent"]
    legacy = isinstance(agents, dict)
    if legacy:
        agents = [agents]
    if not isinstance(agents, list) or not agents:
        raise ValueError("expected one or more agent connections")
    for agent in agents:
        kind = agent["kind"]
        home = agent.get("home") or (config["env"].get(HOME_KEY[kind], "") if legacy else "")
        model = agent.get("model", "")
        if not legacy and (not os.path.isabs(home) or not isinstance(model, str) or not model.strip()):
            raise ValueError("each connection needs an absolute home and a model")
        yield agent, kind, home, model


def save_limits(path, limits):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as out:
        try:
            json.dump(limits, out)
            out.flush()
            os.replace(out.name, path)
        finally:
            Path(out.name).unlink(missing_ok=True)


def setup_command(kind, binary, model):
    option = ["--model", model] if model else []
    if kind == "claude":
        return [binary, "-p", *option, "--permission-mode", "bypassPermissions", "--output-format", "stream-json", "--verbose"]
    return [binary, "exec", "--model", model or "gpt-6.2-astra", "--json", "--skip-git-repo-check",
            "--sandbox", "danger-full-access", "-c", "approval_policy=never", "-"]


def attempt_log(prefix, kind, setup):
    if setup:
        return tempfile.NamedTemporaryFile(dir=prefix.parent, mode="wb")
    # Preserve each attempt, including two refusals from different homes of the same provider.
    try:
        return open(f"{prefix}-{kind}.log", "xb")
    except FileExistsError:
        return tempfile.NamedTemporaryFile(prefix=prefix.name + "-", suffix=f"-{kind}.log",
                                           dir=prefix.parent, mode="wb", delete=False)


def run(settings, prefix, command):
    config = json.loads(settings.read_text())
    path = Path(config["folder"]) / "passes" / ".agent-limits.json"
    try:
        limits = json.loads(path.read_text())
    except FileNotFoundError:
        limits = {}
    prompt = sys.stdin.buffer.read()
    for agent, kind, home, model in connections(config):
        key = kind + ":" + home
        if limits.get(key, 0) > time.time():
            continue
        env = os.environ.copy()
        env.pop("RER_STARTER_SETTINGS", None)
        if home:
            for var in HOME_KEY.values():
                env.pop(var, None)
            env[HOME_KEY[kind]] = home
        binary = agent.get("bin") or shutil.which(kind, path=env["PATH"])
        if not binary or not os.path.isabs(binary):
            raise ValueError("agent binary must resolve to an absolute path")
        if command:
            env.update(RER_AGENT_KIND=kind, RER_AGENT_BIN=binary, RER_AGENT_MODEL=model)
        with attempt_log(prefix, kind, command is None) as log:
            result = subprocess.run(command or setup_command(kind, binary, model),
                                    input=prompt, stdout=log, stderr=subprocess.STDOUT, env=env)
            if result.returncode == 0:
                if command is None:
                    # Setup still owns passes/.lock. Keep the private client outside the provider.
                    for selection, script in (("nativeDraftSetup", "native-draft-setup.mjs"),
                                              ("spoolInstallerSetup", "spool-installer.mjs")):
                        if config.get(selection):
                            with open(f"{prefix}.log", "ab") as summary:
                                subprocess.run([config["node"], Path(__file__).with_name(script), settings],
                                               stdout=summary, stderr=subprocess.DEVNULL, check=False)
                return 0
            if result.returncode < 0:
                return 128 - result.returncode
            now = time.time()
            refusal = usage_refusal(kind, Path(log.name), now)
        if refusal is None:
            return result.returncode
        limits = {k: until for k, until in limits.items() if until > now}
        reset, before_work = refusal
        limits[key] = reset
        save_limits(path, limits)
        if not before_work:
            return result.returncode
    return EXHAUSTED


if __name__ == "__main__":
    os.umask(0o077)
    settings, prefix, mode, *command = sys.argv[1:]
    if not ((mode == "--setup" and not command) or (mode == "--" and command)):
        sys.exit("agent_pool.py SETTINGS LOG_PREFIX (--setup | -- COMMAND...)")
    try:
        sys.exit(run(Path(settings), Path(prefix), command or None))
    except (KeyError, TypeError, OSError, ValueError):
        sys.exit("The starter could not load or run its configured agent connection.")
