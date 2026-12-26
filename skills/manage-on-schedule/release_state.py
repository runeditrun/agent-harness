"""Local release dispositions shared by the manager and the watcher."""

from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import tempfile


TOOL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
REPOSITORY = re.compile(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+")
TAG = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
COMMIT = re.compile(r"[0-9a-f]{40}")
UTC = "%Y-%m-%dT%H:%M:%SZ"


def version(tag):
    return tuple(map(int, TAG.fullmatch(tag).groups()))


def save_state(path, state):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as output:
        scratch = Path(output.name)
        try:
            json.dump(state, output)
            output.flush()
            os.replace(scratch, path)
        finally:
            scratch.unlink(missing_ok=True)


def read_state(path, live=False):
    def unique(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("duplicate field in release state")
        return fields

    try:
        with path.open() as stream:
            if live:
                try:
                    fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
                    return {}  # No writer holds this file. Ignore even a complete leftover.
                except BlockingIOError:
                    pass
            state = json.load(stream, object_pairs_hook=unique)
    except FileNotFoundError:
        return {}
    if not isinstance(state, dict) or (live and len(state) != 1):
        raise ValueError(f"invalid {path.name}")
    return state


def deliveries(path, live=False):
    state = read_state(path, live=live)
    for tool, row in state.items():
        if (not TOOL.fullmatch(tool) or not isinstance(row, dict) or set(row) != {"repository", "tag", "commit"}
                or not all(isinstance(value, str) for value in row.values())
                or not REPOSITORY.fullmatch(row["repository"]) or not TAG.fullmatch(row["tag"])
                or not COMMIT.fullmatch(row["commit"])):
            raise ValueError("invalid release delivery")
    return state


def clear_time(value):
    try:
        clear = datetime.strptime(value, UTC).replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        clear = None
    if clear is None or clear.strftime(UTC) != value:
        raise ValueError("hold needs a UTC time in YYYY-MM-DDTHH:MM:SSZ form")
    return clear


class Dispositions:
    def __init__(self, passes):
        self.path = passes / "release-dispositions.json"
        self.checkpoint = passes / "release-watch.json"
        self.active = passes / ".release-dispatch.json"

    def read(self):
        state = read_state(self.path)
        for key, row in state.items():
            parts = key.split(":")
            if (len(parts) != 3 or not TOOL.fullmatch(parts[0]) or not REPOSITORY.fullmatch(parts[1])
                    or not TAG.fullmatch(parts[2]) or key != self.key(*parts)
                    or not isinstance(row, dict) or set(row) != {"commit", "retry_at"}
                    or not isinstance(row["commit"], str) or not COMMIT.fullmatch(row["commit"])):
                raise ValueError("invalid release disposition")
            if row["retry_at"] is not None:
                clear_time(row["retry_at"])
        return state

    @staticmethod
    def key(tool, repository, tag):
        return f"{tool}:{repository.lower()}:{tag}"

    @classmethod
    def matching(cls, state, tool, repository, tag, commit):
        decision = state.get(cls.key(tool, repository, tag))
        if decision is not None and decision["commit"] != commit:
            raise ValueError("release commit differs from the recorded disposition, review manually")
        return decision

    @contextmanager
    def locked(self):
        with self.path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield self.read()

    @contextmanager
    def dispatch(self, tool, release):
        # Only the watcher holding .release-watch.lock publishes here. The separate
        # flock lasts just for this dispatch, so even a crash leaves no usable proof.
        with self.active.open("w") as proof:
            try:
                json.dump({tool: release}, proof)
                proof.flush()
                fcntl.flock(proof, fcntl.LOCK_EX)
                yield
            finally:
                self.active.unlink(missing_ok=True)

    def reviewed(self, tool, repository, tag, sha):
        """Check all local bindings, returning whether one covers this exact review."""
        live = deliveries(self.active, live=True).get(tool)
        if live is not None and live != {"repository": repository.lower(), "tag": tag, "commit": sha}:
            raise ValueError("review differs from the release being dispatched")
        last = deliveries(self.checkpoint).get(tool)
        if last and last["tag"] == tag and last["repository"].lower() == repository.lower():
            if last["commit"] != sha:
                raise ValueError("reviewed commit differs from the delivered release")
            return True
        return live is not None

    def acknowledge(self, tool, delivery):
        # Publish the checkpoint before retiring the live proof. Exit zero
        # acknowledges the wake but cannot supply a manager decision.
        with self.locked() as state:
            decision = self.matching(state, tool, **delivery)
            delivered = deliveries(self.checkpoint)
            last = delivered.get(tool, {})
            same_publisher = last.get("repository", "").lower() == delivery["repository"]
            if same_publisher and last["tag"] == delivery["tag"] and last["commit"] != delivery["commit"]:
                raise ValueError("delivered commit changed during dispatch, review manually")
            if not same_publisher or version(delivery["tag"]) > version(last["tag"]):
                delivered[tool] = delivery
                save_state(self.checkpoint, delivered)
            return decision

    def record(self, tool, repository, tag, sha, retry_at, now):
        if retry_at is not None and clear_time(retry_at) <= now:
            raise ValueError("hold needs a future UTC time in YYYY-MM-DDTHH:MM:SSZ form")
        key = self.key(tool, repository, tag)
        with self.locked() as state:
            # A dispatch may have started or returned during a manual proof check.
            self.reviewed(tool, repository, tag, sha)
            prior = self.matching(state, tool, repository, tag, sha)
            if prior is not None and prior["retry_at"] is None and retry_at is not None:
                raise ValueError("release is already final")
            state[key] = {"commit": sha, "retry_at": retry_at}
            save_state(self.path, state)


def due(disposition, sha, now):
    return (disposition["commit"] == sha and disposition["retry_at"] is not None
            and disposition["retry_at"] <= now.strftime(UTC))
