"""Local release dispositions shared by the manager and the watcher."""

import ctypes
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import tempfile


TAG = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
COMMIT = re.compile(r"[0-9a-f]{40}")
UTC = "%Y-%m-%dT%H:%M:%SZ"


def save_state(path, state):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as output:
        scratch = Path(output.name)
        try:
            json.dump(state, output)
            output.flush()
            os.replace(scratch, path)
        finally:
            scratch.unlink(missing_ok=True)


class Dispositions:
    def __init__(self, passes):
        self.path = passes / "release-dispositions.json"

    def read(self):
        try:
            return json.loads(self.path.read_text())
        except FileNotFoundError:
            return {}

    @staticmethod
    def key(tool, repository, tag):
        return f"{tool}:{repository.lower()}:{tag}"

    def record(self, tool, repository, tag, sha, retry_at, now, *, refused=False, taken=False, serving=None):
        if retry_at is not None:
            try:
                clear = datetime.strptime(retry_at, UTC).replace(tzinfo=timezone.utc)
            except ValueError:
                raise ValueError("hold needs a UTC time in YYYY-MM-DDTHH:MM:SSZ form") from None
            if clear.strftime(UTC) != retry_at or clear <= now:
                raise ValueError("hold needs a future UTC time in YYYY-MM-DDTHH:MM:SSZ form")
        key = self.key(tool, repository, tag)
        with self.path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            state = self.read()
            prior = state.get(key)
            if prior is not None:
                if prior["commit"] != sha:
                    raise ValueError("release commit differs from the recorded tag")
                if prior["retry_at"] is None and retry_at is not None:
                    raise ValueError("release is already final")
                if tool == "happytohelp" and prior["retry_at"] is None:
                    if not refused or "taken" in prior:
                        return
                if tool == "spool" and prior["retry_at"] is None:
                    if taken and prior.get("taken") is not True:
                        raise ValueError("release already has a final disposition")
                    return
                if prior.get("taken") is True and prior["retry_at"] is None and not taken:
                    # Repeating the plain finish never drops a recorded take.
                    return
            state[key] = {"commit": sha, "retry_at": retry_at}
            if refused:
                state[key]["taken"] = False
            if taken:
                state[key]["taken"] = True
            if serving is not None:
                state[key]["serving"] = serving
            save_state(self.path, state)

    def observed(self, key, commit, serving):
        """Record the deployment the runner read back for a final take of this commit. Return its row."""
        with self.path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            state = self.read()
            row = state.get(key)
            if not (isinstance(row, dict) and row.get("taken") is True and row.get("commit") == commit
                    and row.get("retry_at") is None):
                return None
            if row.get("serving") != serving:
                row["serving"] = serving
                save_state(self.path, state)
            return row


def parent(pid):
    """The parent PID of a process this user can see, or 0. No helper program: a sealed pass cannot run ps."""
    try:
        return int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
    except (OSError, IndexError, ValueError):
        pass
    try:
        # macOS: struct proc_bsdinfo from proc_pidinfo(PROC_PIDTBSDINFO); pbi_ppid is its fifth 32-bit field.
        info = (ctypes.c_uint32 * 34)()
        size = ctypes.sizeof(info)
        if ctypes.CDLL(None).proc_pidinfo(pid, 3, ctypes.c_uint64(0), info, size) == size:
            return info[4]
    except (OSError, AttributeError):
        pass
    return 0


def descends(ancestor):
    """This process runs under the process `ancestor`."""
    pid = os.getppid()
    for _ in range(64):
        if pid == ancestor:
            return True
        if pid <= 1:
            return False
        pid = parent(pid)
    return False


def manager_pass(company):
    """Raise unless this process runs inside the manager pass that holds the company's pass lock.

    The runner names its seat and PID in its own lock. A caller must carry that PID and
    descend from that runner, so a lock someone else holds, or a PID only named in the
    environment, is not ownership.
    """
    runner = os.environ.get("MANAGER_RUNNER_PID", "")
    try:
        owner = (company / "passes/.lock/runner").read_text()
    except OSError:
        owner = None
    if not runner.isdecimal() or owner != "manager " + runner or not descends(int(runner)):
        raise ValueError("this runs only inside the company's own manager pass")


def due(disposition, sha, now):
    return (disposition["commit"] == sha and disposition["retry_at"] is not None
            and disposition["retry_at"] <= now.strftime(UTC))
