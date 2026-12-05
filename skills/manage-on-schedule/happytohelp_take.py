"""Finish the selected .67 release only after the locked manager's serving readback."""
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from release_state import Dispositions, save_state, UTC

RELEASE = ("happytohelp", "just-every/run-happytohelp", "v0.4.67")
SOURCE = "60805580328ab155dcee61891bfe6ceb3000df36"
KEY = Dispositions.key(*RELEASE)
LEGACY = {"commit": SOURCE, "retry_at": None}


def check_prior(prior, reconcile):
    if isinstance(prior, dict) and prior.get("taken") is True and "serving" in prior and prior.get("commit") == SOURCE and prior.get("retry_at") is None:
        return
    if reconcile:
        if prior != LEGACY:
            raise ValueError("reconciliation requires the original unclassified final row")
    elif prior is not None:
        if not isinstance(prior, dict) or set(prior) != {"commit", "retry_at"} or prior["commit"] != SOURCE or not isinstance(prior["retry_at"], str):
            raise ValueError("a final, changed or ambiguous disposition cannot be taken")
        datetime.strptime(prior["retry_at"], UTC)


def request(company, subject, sha, reconcile):
    lock = company / "passes/.lock"
    manager = os.environ.get("MANAGER_RUNNER_PID")
    if subject != RELEASE or sha != SOURCE or not manager or (lock / "manager").read_text() != manager:
        raise ValueError("take requires the selected release in its ordinary manager pass")
    rows = Dispositions(lock.parent).read()
    if not isinstance(rows, dict) or (KEY in rows and not isinstance(rows[KEY], dict)):
        raise ValueError("ambiguous release disposition")
    prior = rows.get(KEY)
    check_prior(prior, reconcile)
    value = {"prior": prior, "reconcile": reconcile}
    path = lock / "happytohelp-take.json"
    try:
        with path.open("x") as stream:
            json.dump(value, stream)
    except FileExistsError:
        if json.loads(path.read_text()) != value:
            raise ValueError("a different take is already pending")
    print("Serving verification requested for the end of this manager pass.")


def finish(company, settings, node):
    lock = company / "passes/.lock"
    if (lock / "manager").read_text() != os.environ["MANAGER_RUNNER_PID"]:
        raise ValueError("manager pass changed")
    pending = json.loads((lock / "happytohelp-take.json").read_text())
    prior = pending["prior"]
    check_prior(prior, pending["reconcile"])
    starter = Path(__file__).resolve().parents[2] / "starter"
    proof = subprocess.run([node, starter / "happytohelp-serving.mjs", settings],
                           cwd=company, check=True, capture_output=True, text=True, timeout=60)
    serving = json.loads(proof.stdout)
    record = dict(LEGACY, taken=True, serving=serving)
    dispositions = Dispositions(lock.parent)
    with dispositions.path.with_suffix(".lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        rows = dispositions.read()
        if (KEY in rows) != (prior is not None) or rows.get(KEY) != prior or (prior and prior.get("taken") is True and prior != record):
            raise ValueError("the recorded disposition or serving identity changed")
        rows[KEY] = record
        save_state(dispositions.path, rows)
    print(datetime.now(timezone.utc).strftime(UTC), "reconciled" if pending["reconcile"] else "verified",
          RELEASE[2], SOURCE, "serving", serving["sourceSha"], serving["versionId"], serving["fingerprint"])


if __name__ == "__main__":
    try:
        finish(Path.cwd(), *sys.argv[1:])
    except (KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError):
        sys.exit("HappyToHelp take held: serving verification or release disposition unavailable")
