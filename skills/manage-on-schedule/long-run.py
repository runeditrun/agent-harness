#!/usr/bin/env python3
"""Run a command longer than one shell call, and pick up its result (a deploy of a tool with many migrations takes ten minutes or more).

    python3 -I pack/skills/manage-on-schedule/long-run.py start ID -- COMMAND ARG...   starts it on its own and returns at once
    python3 -I pack/skills/manage-on-schedule/long-run.py wait ID [SECONDS]            waits up to SECONDS (at most 570), then says where it is
    python3 -I pack/skills/manage-on-schedule/long-run.py status [ID]                  says where each run (or one) is, without waiting
    python3 -I pack/skills/manage-on-schedule/long-run.py stop ID                      ends that run's own process group

The command runs exactly as given (no shell), in the folder `start` is called from, with `start`'s environment, so
`MANAGER_ROLL=tool NODE_OPTIONS=... python3 -I .../long-run.py start ID -- rer business run --grant G -- rer deploy ...` is the guarded roll
it looks like: the pass guard reads the command after `--`. The run lives under <company>/work/long-runs/ID/ and outlives the shell call,
and the pass: `log` (the command's output, 0600), `argv`, `pid`, and `exit` once it ends. Nothing of the log is printed here: read it
with the redacting `grep` the pass already uses. `wait` and `status` end with `running`, `exit N`, `stopped` or `lost` (the process is gone with
no exit recorded), so a later pass can pick up a run an earlier one started. The company is the nearest folder above here holding `passes/`.
"""
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,60}")
LONGEST_WAIT = 570  # under a shell call's ten minutes
RUNNER = 'R=$1; shift; "$@"; code=$?; echo "$code" > "$R/exit.tmp" && mv "$R/exit.tmp" "$R/exit"'


def company_folder():
    here = Path.cwd().resolve()
    for folder in (here, *here.parents):
        if (folder / "passes").is_dir():
            return folder
    raise SystemExit("long-run: run it from the company folder (the one holding passes/)")


def run_folder(name, must_exist=True):
    if not ID.fullmatch(name):
        raise SystemExit("long-run: an id is letters, digits, dot, dash and underscore, up to 61 characters")
    folder = company_folder() / "work" / "long-runs" / name
    if must_exist and not folder.is_dir():
        raise SystemExit(f"long-run: no run {name}")
    return folder


def alive(folder):
    """The run's shell is still its process: its pid exists and its command line names this run's folder."""
    try:
        pid = int((folder / "pid").read_text())
        os.kill(pid, 0)
        line = subprocess.run(["ps", "-o", "args=", "-p", str(pid)], capture_output=True, text=True).stdout
    except (OSError, ValueError):
        return None
    return pid if str(folder) in line else None


def state(folder):
    exit_file = folder / "exit"
    if exit_file.exists():
        code = exit_file.read_text().strip()
        return "stopped" if code == "stopped" else f"exit {code}"
    return "running" if alive(folder) else "lost"


def report(folder):
    started = float((folder / "started").read_text())
    ended = (folder / "exit").stat().st_mtime if (folder / "exit").exists() else time.time()
    print(f"{folder.name}: {state(folder)} after {int(ended - started)}s, log {folder / 'log'}")


def start(name, argv):
    if not argv:
        raise SystemExit("long-run: give the command after --")
    folder = run_folder(name, must_exist=False)
    os.umask(0o077)
    folder.parent.mkdir(parents=True, exist_ok=True)
    try:
        folder.mkdir()
    except FileExistsError:
        raise SystemExit(f"long-run: run {name} exists; read it with status, or use a new id") from None
    (folder / "argv").write_text(json.dumps(argv))
    (folder / "started").write_text(str(time.time()))
    with open(folder / "log", "wb") as log:
        child = subprocess.Popen(["/bin/sh", "-c", RUNNER, "sh", str(folder), *argv], stdin=subprocess.DEVNULL,
                                 stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    (folder / "pid").write_text(str(child.pid))
    print(f"{name}: started, pid {child.pid}, log {folder / 'log'}")


def wait(name, seconds):
    folder = run_folder(name)
    deadline = time.time() + min(seconds, LONGEST_WAIT)
    while state(folder) == "running" and time.time() < deadline:
        time.sleep(2)
    report(folder)


def stop(name):
    folder = run_folder(name)
    pid = alive(folder)
    if pid is None:
        return report(folder)
    os.killpg(pid, signal.SIGTERM)
    for _ in range(30):
        time.sleep(0.5)
        if alive(folder) is None:
            break
    else:
        os.killpg(pid, signal.SIGKILL)
    if not (folder / "exit").exists():
        (folder / "exit").write_text("stopped\n")
    report(folder)


def main(args):
    if args[:1] == ["start"] and len(args) >= 3 and args[2] == "--":
        return start(args[1], args[3:])
    if args[:1] == ["wait"] and len(args) in (2, 3):
        return wait(args[1], int(args[2]) if len(args) == 3 else LONGEST_WAIT - 30)
    if args[:1] == ["stop"] and len(args) == 2:
        return stop(args[1])
    if args[:1] == ["status"] and len(args) in (1, 2):
        names = [args[1]] if len(args) == 2 else sorted(p.name for p in (company_folder() / "work" / "long-runs").glob("*") if p.is_dir())
        for name in names:
            report(run_folder(name))
        return
    raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
