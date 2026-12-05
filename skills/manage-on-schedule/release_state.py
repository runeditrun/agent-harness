"""Local release dispositions shared by the manager and the watcher."""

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

    def record(self, tool, repository, tag, sha, retry_at, now, *, refused=False, taken=False):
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
            state[key] = {"commit": sha, "retry_at": retry_at}
            if refused:
                state[key]["taken"] = False
            if taken:
                state[key]["taken"] = True
            save_state(self.path, state)


def due(disposition, sha, now):
    return (disposition["commit"] == sha and disposition["retry_at"] is not None
            and disposition["retry_at"] <= now.strftime(UTC))
