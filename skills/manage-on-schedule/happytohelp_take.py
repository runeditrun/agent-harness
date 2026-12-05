"""Finish a signed HappyToHelp take only after the locked manager's serving readback."""
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from release_state import COMMIT, Dispositions, save_state, TAG, UTC

TOOL, REPOSITORY = "happytohelp", "just-every/run-happytohelp"
# 0.4.67 is the first release whose installer door binds each draft key to its grant.
FLOOR = (0, 4, 67)


def selected(subject, sha=None):
    tool, repository, tag = subject
    match = TAG.fullmatch(tag)
    return (tool == TOOL and repository == REPOSITORY and match is not None
            and tuple(map(int, match.groups())) >= FLOOR and (sha is None or COMMIT.fullmatch(sha) is not None))


def legacy(sha):
    return {"commit": sha, "retry_at": None}


def check_prior(prior, sha, reconcile):
    if isinstance(prior, dict) and prior.get("taken") is True and "serving" in prior and prior.get("commit") == sha and prior.get("retry_at") is None:
        return
    if reconcile:
        if prior != legacy(sha):
            raise ValueError("reconciliation requires the original unclassified final row")
    elif prior is not None:
        if not isinstance(prior, dict) or set(prior) != {"commit", "retry_at"} or prior["commit"] != sha or not isinstance(prior["retry_at"], str):
            raise ValueError("a final, changed or ambiguous disposition cannot be taken")
        datetime.strptime(prior["retry_at"], UTC)


def request(company, subject, sha, reconcile):
    lock = company / "passes/.lock"
    manager = os.environ.get("MANAGER_RUNNER_PID")
    if not selected(subject, sha) or not manager or (lock / "manager").read_text() != manager:
        raise ValueError("take requires a signed HappyToHelp release in its ordinary manager pass")
    rows = Dispositions(lock.parent).read()
    key = Dispositions.key(*subject)
    if not isinstance(rows, dict) or (key in rows and not isinstance(rows[key], dict)):
        raise ValueError("ambiguous release disposition")
    prior = rows.get(key)
    check_prior(prior, sha, reconcile)
    value = {"tag": subject[2], "commit": sha, "prior": prior, "reconcile": reconcile}
    path = lock / "happytohelp-take.json"
    try:
        with path.open("x") as stream:
            json.dump(value, stream)
    except FileExistsError:
        if json.loads(path.read_text()) != value:
            raise ValueError("a different take is already pending")
    print("Serving verification requested for the end of this manager pass.")


def published(tag, sha):
    # The watcher delivered this tag after its green publisher run. Recheck the
    # publisher's tag still peels to the same commit before recording the take.
    watch = runpy.run_path(str(Path(__file__).resolve().parent / "release-watch.py"))
    refs = f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}"
    if watch["remote_tags"](REPOSITORY, refs).get(tag) != sha:
        raise ValueError("the publisher tag does not name this commit")


def private_settings(settings):
    fd = os.open(settings, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd) as stream:
        info = os.fstat(stream.fileno())
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("private settings required")
        return json.load(stream)


def advance(settings, version, sha):
    """Move an adopted draft seat to the release this take verified serving."""
    config = private_settings(settings)
    setup, seat = config.get("nativeDraftSetup"), (config.get("specialists") or {}).get(TOOL)
    if setup is None and seat is None:
        return
    if not isinstance(setup, dict) or not isinstance(seat, dict) or not isinstance(seat.get("draftWork"), dict) or \
            setup.get("version") != seat.get("version") or setup.get("sourceCommit") != seat.get("sourceCommit") or \
            seat["draftWork"].get("sourceCommit") != seat.get("sourceCommit"):
        raise ValueError("draft seat is not an explicit adoption")
    if setup["version"] == version and setup["sourceCommit"] == sha:
        return
    setup.update(version=version, sourceCommit=sha)
    seat.update(version=version, sourceCommit=sha, draftWork={**seat["draftWork"], "sourceCommit": sha})
    temp = Path(f"{settings}.take-{os.getpid()}")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(config, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, settings)
    finally:
        temp.unlink(missing_ok=True)


def finish(company, settings, node):
    lock = company / "passes/.lock"
    if (lock / "manager").read_text() != os.environ["MANAGER_RUNNER_PID"]:
        raise ValueError("manager pass changed")
    pending = json.loads((lock / "happytohelp-take.json").read_text())
    tag, sha, prior = pending["tag"], pending["commit"], pending["prior"]
    subject = (TOOL, REPOSITORY, tag)
    if not selected(subject, sha):
        raise ValueError("take is not a signed HappyToHelp release")
    check_prior(prior, sha, pending["reconcile"])
    published(tag, sha)
    starter = Path(__file__).resolve().parents[2] / "starter"
    proof = subprocess.run([node, starter / "happytohelp-serving.mjs", settings, tag[1:], sha],
                           cwd=company, check=True, capture_output=True, text=True, timeout=60)
    serving = json.loads(proof.stdout)
    record = dict(legacy(sha), taken=True, serving=serving)
    key = Dispositions.key(*subject)
    dispositions = Dispositions(lock.parent)
    with dispositions.path.with_suffix(".lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        rows = dispositions.read()
        if (key in rows) != (prior is not None) or rows.get(key) != prior or (prior and prior.get("taken") is True and prior != record):
            raise ValueError("the recorded disposition or serving identity changed")
        rows[key] = record
        save_state(dispositions.path, rows)
    advance(settings, tag[1:], sha)
    print(datetime.now(timezone.utc).strftime(UTC), "reconciled" if pending["reconcile"] else "verified",
          tag, sha, "serving", serving["sourceSha"], serving["versionId"], serving["fingerprint"])


if __name__ == "__main__":
    try:
        finish(Path.cwd(), *sys.argv[1:])
    except ValueError as error:
        sys.exit(f"HappyToHelp take held: {error}")
    except subprocess.SubprocessError:
        sys.exit("HappyToHelp take held: the Worker does not serve this release")
    except (KeyError, OSError, TypeError):
        sys.exit("HappyToHelp take held: serving verification or release disposition unavailable")
