"""Local release dispositions shared by the manager and the watcher."""

from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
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
        self.pending = passes / "release-pending.json"
        self.reopened = passes / "release-reopened.json"
        self.watch_lock = passes / ".release-watch.lock"

    def keyed(self, path):
        state = read_state(path)
        for key in state:
            parts = key.split(":")
            if (len(parts) != 3 or not TOOL.fullmatch(parts[0]) or not REPOSITORY.fullmatch(parts[1])
                    or not TAG.fullmatch(parts[2]) or key != self.key(*parts)):
                raise ValueError(f"invalid release identity in {path.name}")
        return state

    def read(self):
        state = self.keyed(self.path)
        for row in state.values():
            if (not isinstance(row, dict) or set(row) != {"commit", "retry_at"}
                    or not isinstance(row["commit"], str) or not COMMIT.fullmatch(row["commit"])):
                raise ValueError("invalid release disposition")
            if row["retry_at"] is not None:
                clear_time(row["retry_at"])
        return state

    def proofs(self, path):
        bound = self.keyed(path)
        if any(not isinstance(sha, str) or not COMMIT.fullmatch(sha) for sha in bound.values()):
            raise ValueError(f"invalid release proof in {path.name}")
        return bound

    def bindings(self):
        # The checkpoint is a high water mark per tool. Keep displaced proof
        # only while the decision is missing or disagrees with the delivery.
        bound = self.proofs(self.pending)
        for tool, last in deliveries(self.checkpoint).items():
            key = self.key(tool, last["repository"], last["tag"])
            if bound.setdefault(key, last["commit"]) != last["commit"]:
                raise ValueError(f"conflicting deliveries for {key}")
        return bound

    def open_reviews(self, state):
        # A verified fork review is not a delivery at either publisher.
        # The old final masks an interrupted reopen, as does any later decision.
        return {key: sha for key, sha in self.proofs(self.reopened).items() if key not in state}

    @staticmethod
    def key(tool, repository, tag):
        return f"{tool}:{repository.lower()}:{tag}"

    @staticmethod
    def latest_final(state, tool, repository):
        # A finish can precede delivery and outlive the publisher's tag.
        prefix = f"{tool}:{repository.lower()}:"
        return max((version(key.removeprefix(prefix)) for key, row in state.items()
                    if key.startswith(prefix) and row["retry_at"] is None), default=())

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
        key = self.key(tool, repository, tag)
        bound = self.bindings().get(key)
        if bound is not None and bound != sha:
            raise ValueError("reviewed commit differs from the delivered release")
        reopened = self.proofs(self.reopened).get(key)
        if reopened is not None and reopened != sha:
            raise ValueError("reviewed commit differs from the reopened release")
        return live is not None or bound is not None or reopened is not None

    def acknowledge(self, tool, delivery):
        # Publish the checkpoint before retiring the live proof. Exit zero
        # acknowledges the wake but cannot supply a manager decision.
        with self.locked() as state:
            self.reviewed(tool, delivery["repository"], delivery["tag"], delivery["commit"])
            decision = self.matching(state, tool, **delivery)
            delivered = deliveries(self.checkpoint)
            last = delivered.get(tool, {})
            same_publisher = last.get("repository", "").lower() == delivery["repository"]
            if not same_publisher or version(delivery["tag"]) > version(last["tag"]):
                if last:
                    # Save first. An interruption can leave the same proof in
                    # both files, never a checkpoint that lost the old proof.
                    saved = self.keyed(self.pending)
                    key = self.key(tool, last["repository"], last["tag"])
                    pending = {**saved, key: last["commit"]}
                    for name, sha in list(pending.items()):
                        if name.startswith(tool + ":") and state.get(name, {}).get("commit") == sha:
                            del pending[name]
                    if pending != saved:
                        save_state(self.pending, pending)
                delivered[tool] = delivery
                save_state(self.checkpoint, delivered)
            return decision

    @contextmanager
    def idle_watcher(self):
        # Older watchers hold this lock but publish no live identity. Never
        # wait for one here: it may be waiting for this manager to return.
        with self.watch_lock.open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("release watcher active, retry after it returns") from None
            yield

    def record(self, tool, repository, tag, sha, retry_at, now, verified):
        if retry_at is not None and clear_time(retry_at) <= now:
            raise ValueError("hold needs a future UTC time in YYYY-MM-DDTHH:MM:SSZ form")
        key = self.key(tool, repository, tag)
        with self.locked() as state:
            # A dispatch may have started or returned during a manual proof check.
            bound = self.reviewed(tool, repository, tag, sha)
            prior = self.matching(state, tool, repository, tag, sha)
            if prior is not None and prior["retry_at"] is None and retry_at is not None:
                raise ValueError("release is already final")
            state[key] = {"commit": sha, "retry_at": retry_at}
            if prior is not None or bound:
                save_state(self.path, state)
            elif verified:
                with self.idle_watcher():
                    save_state(self.path, state)
            else:
                raise ValueError("local release evidence changed during review")

    def disputed(self, state, tool, repository, tag, sha, original, decision):
        key = self.key(tool, repository, tag)
        source = self.key(tool, original, tag)
        bound = self.bindings()
        if bound.get(source) != sha or state.get(key) != decision:
            raise ValueError("delivery or disposition differs from the reported dispute")
        if source == key:
            if sha == decision["commit"]:
                raise ValueError("delivery and disposition agree")
        elif key in bound or decision != {"commit": sha, "retry_at": None}:
            raise ValueError("expected a final without its own delivery at the other publisher")
        evidence = {"delivery": {source: sha}, "disposition": {key: decision}}
        digest = hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
        if source != key:
            # A fresh manual finish can be byte-identical to the old one.
            # Replacement during verification or since an attempted repair
            # vetoes a retry. File metadata never establishes misattribution.
            info = self.path.stat()
            evidence["disposition_file"] = [info.st_ino, info.st_mtime_ns]
        return self.path.with_name(f"release-dispute-{digest}.json"), evidence

    def reopen(self, tool, repository, tag, sha, original, decision, checked):
        """Remove only the explicitly disputed decision. Caller verified sha and holds the watch lock."""
        with self.locked() as state:
            archive, evidence = self.disputed(state, tool, repository, tag, sha, original, decision)
            if (archive, evidence) != checked:
                raise ValueError("disputed records changed during verification")
            key = self.key(tool, repository, tag)
            fork = original.lower() != repository.lower()
            if fork:
                reopened = self.proofs(self.reopened)
                if key in reopened and (reopened[key] != sha or not archive.exists()):
                    raise ValueError("release already reopened, check the original dispute")
            # Keep the two original records together before removing anything.
            # This copy never serves as proof.
            if archive.exists():
                if read_state(archive) != evidence:
                    raise ValueError("saved release dispute differs")
            else:
                save_state(archive, evidence)
            if fork and key not in reopened:
                # Save the watched publisher's own verification first. Removing
                # the final below makes it visible, even after a restart.
                reopened[key] = sha
                save_state(self.reopened, reopened)
            del state[key]
            save_state(self.path, state)
            return archive


def due(disposition, sha, now):
    return (disposition["commit"] == sha and disposition["retry_at"] is not None
            and disposition["retry_at"] <= now.strftime(UTC))
