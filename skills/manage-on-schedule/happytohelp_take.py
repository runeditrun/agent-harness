"""Record a HappyToHelp take after the locked manager's serving readback, then admit
its draft work only on the publisher's signed evidence.

The take says which release the Worker serves. It grants no draft authority. That
needs the company's retained publisher packet for the serving release, the
publisher's signature over it, and a draft-work contract this pack's caller
implements. A release without that evidence keeps its take and holds its drafts.
"""
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import publisher_register
import publisher_release
from publisher_release import Held
from release_state import COMMIT, Dispositions, save_state, TAG, UTC

TOOL, REPOSITORY = "happytohelp", "just-every/run-happytohelp"
STATEMENT = {"project": "just-every/happytohelp", "repository": "https://github.com/" + REPOSITORY}
# The draft-work contract the caller in starter/native-draft.mjs implements.
CONTRACT = {"id": "happytohelp.installer-drafts", "revision": 1, "installerJob": "support-drafts",
            "scope": "happytohelp.drafts.prepare", "resource": "happytohelp://draft-jobs/next"}
CONTRACT_NAME = f"{CONTRACT['id']}/{CONTRACT['revision']}"
# 0.4.67's publisher statement binds its source and declares no agent contract.
# The caller was proved against this statement's signed archive in isolation
# (one unsent draft, replay still one, zero deliveries), so it is qualified by digest.
QUALIFIED_STATEMENTS = {"cdcd8e1ad54ad8e7a1d2f389a4e187452be772443eec3101be289e596f58fe24"}


def selected(subject, sha=None):
    tool, repository, tag = subject
    return (tool == TOOL and repository == REPOSITORY and TAG.fullmatch(tag) is not None
            and (sha is None or COMMIT.fullmatch(sha) is not None))


def legacy(sha):
    return {"commit": sha, "retry_at": None}


def stamp():
    return datetime.now(timezone.utc).strftime(UTC)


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
        raise ValueError("take requires a HappyToHelp release in its ordinary manager pass")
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
            raise ValueError("a different serving verification is pending") from None
    print("Serving verification requested for the end of this manager pass.")


def published(tag, sha):
    # The watcher delivered this tag after its green publisher run. Recheck the
    # publisher's tag still peels to the same commit before recording the take.
    watch = runpy.run_path(str(Path(__file__).resolve().parent / "release-watch.py"))
    refs = f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}"
    if watch["remote_tags"](REPOSITORY, refs).get(tag) != sha:
        raise ValueError("the publisher tag does not name this commit")


def private_json(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd) as stream:
        info = os.fstat(stream.fileno())
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("private settings required")
        return json.load(stream)


def serving_now(company, settings, node, version, sha):
    starter = Path(__file__).resolve().parents[2] / "starter"
    proof = subprocess.run([node, starter / "happytohelp-serving.mjs", settings, version, sha],
                           cwd=company, check=True, capture_output=True, text=True, timeout=60)
    return json.loads(proof.stdout)


def write_row(dispositions, key, expected, record):
    with dispositions.path.with_suffix(".lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        rows = dispositions.read()
        if rows.get(key) != expected:
            raise ValueError("the recorded disposition changed")
        rows[key] = record
        save_state(dispositions.path, rows)


def take(company, settings, node, pending):
    tag, sha, prior = pending["tag"], pending["commit"], pending["prior"]
    if not selected((TOOL, REPOSITORY, tag), sha):
        raise ValueError("take is not a HappyToHelp release")
    check_prior(prior, sha, pending["reconcile"])
    published(tag, sha)
    serving = serving_now(company, settings, node, tag[1:], sha)
    record = dict(legacy(sha), taken=True, serving=serving)
    # Admitted draft work belongs to one serving deployment. A repeated take of
    # the same deployment keeps it. A redeploy or put-back is admitted afresh.
    if isinstance(prior, dict) and prior.get("serving") == serving and "draft" in prior:
        record["draft"] = prior["draft"]
    write_row(Dispositions(company / "passes"), Dispositions.key(TOOL, REPOSITORY, tag), prior, record)
    print(stamp(), "reconciled" if pending["reconcile"] else "verified",
          tag, sha, "serving", serving["sourceSha"], serving["versionId"], serving["fingerprint"])


def declared_contract(bundle):
    """The publisher's signed source must declare exactly the contract the caller implements."""
    files = publisher_release.source_members(bundle, ("agent-contracts.json", "deploy.json"))
    if "agent-contracts.json" not in files:
        raise Held("the publisher signed no draft-work contract for this release")
    try:
        declaration, deploy = json.loads(files["agent-contracts.json"]), json.loads(files["deploy.json"])
        contracts = declaration["contracts"]
        if declaration["schema"] != "rer-agent-contracts/1" or declaration["seed"] != TOOL or not isinstance(contracts, list):
            raise ValueError
        named = [item for item in contracts if isinstance(item, dict) and item.get("id") == CONTRACT["id"]]
        installer_job = deploy["installerJob"]
    except (ValueError, KeyError, TypeError):
        raise Held("the publisher's signed contract declaration is unusable") from None
    if len(named) != 1 or type(named[0].get("revision")) is not int or \
            any(named[0].get(field) != value for field, value in CONTRACT.items()) or installer_job != CONTRACT["installerJob"]:
        raise Held("the publisher signed a different draft-work contract")


def draft_evidence(company, config, node, version, sha):
    rer = config.get("rer")
    if not isinstance(rer, str) or not os.path.isabs(rer):
        raise Held("the paired rer is unavailable")
    with publisher_release.verified(company, TOOL, version, sha, STATEMENT, node, rer) as (evidence, bundle):
        basis = "qualified statement"
        if evidence["statement"] not in QUALIFIED_STATEMENTS:
            declared_contract(bundle)
            basis = "signed declaration"
    return {"contract": CONTRACT_NAME, "statement": evidence["statement"], "basis": basis}


def advance(settings, version, sha):
    """Move an adopted draft seat to the release whose draft work was admitted."""
    config = private_json(settings)
    setup, seat = config.get("nativeDraftSetup"), (config.get("specialists") or {}).get(TOOL)
    if setup is None and seat is None:
        return
    if not isinstance(setup, dict) or not isinstance(seat, dict) or not isinstance(seat.get("draftWork"), dict) or \
            setup.get("version") != seat.get("version") or setup.get("sourceCommit") != seat.get("sourceCommit") or \
            seat["draftWork"].get("sourceCommit") != seat.get("sourceCommit"):
        raise Held("the draft seat is not an explicit adoption")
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
    print(stamp(), "draft seat moved to", "v" + version, sha)


def admit(company, settings, node):
    """Admit draft work for the take of the deployed release, and bring its adopted seat to it.

    Runs at the end of every ordinary manager pass, so evidence that arrives after
    a take, or a seat move an interruption cut short, completes on the next pass.
    """
    config = private_json(settings)
    release = config.get("happyToHelpRelease")
    if not isinstance(release, dict):
        return
    version = private_json(release["stateFile"])["receipt"]["source"]["version"]
    tag = "v" + version
    dispositions = Dispositions(company / "passes")
    key = Dispositions.key(TOOL, REPOSITORY, tag)
    row = dispositions.read().get(key)
    if not TAG.fullmatch(tag) or not isinstance(row, dict) or row.get("taken") is not True or \
            not isinstance(row.get("serving"), dict) or not isinstance(row.get("commit"), str):
        raise Held("the deployed release has no take")
    sha = row["commit"]
    if "draft" not in row:
        try:
            current = serving_now(company, settings, node, version, sha)
        except subprocess.SubprocessError:
            current = None
        if current != row["serving"]:
            raise Held("the Worker does not serve the taken deployment")
        # The registry must name the release this take serves before its packet can admit anything.
        try:
            print(stamp(), publisher_register.register(company, TOOL, node, config, expect=(version, sha))[1])
        except Held as error:
            print(stamp(), f"{TOOL} publisher packet held: {error}")
            raise Held("the serving release's publisher packet is not registered") from None
        draft = draft_evidence(company, config, node, version, sha)
        write_row(dispositions, key, row, {**row, "draft": draft})
        print(stamp(), "draft work admitted", tag, sha, draft["contract"], draft["statement"], draft["basis"])
    elif not isinstance(row["draft"], dict) or row["draft"].get("contract") != CONTRACT_NAME:
        raise Held("the take admits a different draft-work contract")
    advance(settings, version, sha)


def finish(company, settings, node):
    lock = company / "passes/.lock"
    if (lock / "manager").read_text() != os.environ["MANAGER_RUNNER_PID"]:
        raise ValueError("manager pass changed")
    pending = lock / "happytohelp-take.json"
    if pending.exists():
        take(company, settings, node, json.loads(pending.read_text()))
    try:
        admit(company, settings, node)
    except Held as error:
        print(stamp(), f"HappyToHelp draft work held: {error}")
    except (KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError):
        print(stamp(), "HappyToHelp draft work held: release or seat state unavailable")


if __name__ == "__main__":
    try:
        finish(Path.cwd(), *sys.argv[1:])
    except ValueError as error:
        sys.exit(f"HappyToHelp take held: {error}")
    except subprocess.SubprocessError:
        sys.exit("HappyToHelp take held: the Worker does not serve this release")
    except (KeyError, OSError, TypeError):
        sys.exit("HappyToHelp take held: serving verification or release disposition unavailable")
