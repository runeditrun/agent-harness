"""Admit a taken release's publisher packet into the company's protected registry.

One path for every tool. After a take records the serving release, the publisher's
handoff archive for it is copied into private scratch, opened with the company's own
store reader, and its bundle verified by the paired rer against the company's
publisher anchors (`publisher_release.check_bundle`). The statement must name the
tool's project and watched repository, and the version, tag and commit of the take.
Only then is the archive retained under its own SHA-256 and the registry's serving
entry moved to it, and the company's own verifier must pass the result. Anything
else changes nothing and holds the tool with its reason.

    python3 -IB pack/skills/manage-on-schedule/publisher_register.py COMPANY TOOL TAG COMMIT
"""

from contextlib import redirect_stdout
from datetime import datetime, timezone
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))

import publisher_release
from publisher_release import Held, company_path
from release_state import COMMIT, TAG, Dispositions

REGISTRY = "publisher-packets.json"


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_private(path, data):
    """Replace `path` atomically with `data`, readable only by this user."""
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def verifies(verifier, tool, version, commit):
    """The company's own verifier passes this tool's serving release."""
    check = subprocess.run([sys.executable, "-IB", str(verifier), tool, version, commit],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600)
    return check.returncode == 0


class Company:
    """The company's settings for one tool's publisher packets."""

    def __init__(self, company, tool):
        try:
            self.policy = json.loads((company / "pass-policy.json").read_bytes())
            self.entry = self.policy["tools"][tool]
        except (OSError, ValueError, KeyError, TypeError):
            raise Held("the company's pass policy names no publisher packets for this tool") from None
        self.verifier = company_path(company, self.entry.get("publisher_putback"),
                                     "the company names no publisher packet verifier for this tool")
        self.company, self.tool = company, tool

    def repository(self):
        try:
            targets = json.loads((self.company / "release-watch.json").read_bytes())
            return next(t["repository"] for t in targets if isinstance(t, dict) and t.get("tool") == self.tool).lower()
        except (OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration):
            raise Held("the company watches no publisher repository for this tool") from None

    def path(self, field, words):
        return company_path(self.company, self.policy.get(field), words)


def taken(company, tool, repository, version, commit):
    """The take row the runner or take command recorded is the serving readback."""
    row = Dispositions(company / "passes").read().get(Dispositions.key(tool, repository, "v" + version))
    if not (isinstance(row, dict) and row.get("taken") is True and row.get("commit") == commit
            and row.get("retry_at") is None):
        raise Held("no serving take records this release and commit")


def register(company, tool, version, commit, node, rer):
    """Return what was done, or raise Held with the reason. Run inside the manager pass."""
    company = Path(company).resolve()
    if not TAG.fullmatch("v" + version) or not COMMIT.fullmatch(commit):
        raise Held("give the serving version and full commit")
    settings = Company(company, tool)
    if verifies(settings.verifier, tool, version, commit):
        return f"{tool} v{version} {commit} publisher packet already serving in the registry"
    if not (company / "passes/.lock").is_dir() or not os.environ.get("MANAGER_RUNNER_PID"):
        raise Held("register the publisher packet inside the company's manager pass")
    repository = settings.repository()
    taken(company, tool, repository, version, commit)
    project = settings.entry.get("publisher_project")
    if not isinstance(project, str) or not project:
        raise Held("the company names no publisher project for this tool")
    anchors = settings.path("publisher_anchors", "the company holds no publisher anchors")
    if not isinstance(rer, (str, Path)) or not os.path.isabs(rer):
        raise Held("the paired rer is unavailable")
    folder = settings.verifier.parent
    try:
        reader = runpy.run_path(str(folder / ".tools/putback.py"))
        retained = Path(reader["STORE"]) / tool / f"{version}.tar.gz"
    except (OSError, KeyError, SyntaxError):
        raise Held("the company's packet store is unavailable") from None
    handoff = settings.path("publisher_handoffs", "the company names no publisher handoff") / tool / f"{version}.tar.gz"
    # A return to a release whose packet is already retained reuses the retained bytes.
    source = handoff if handoff.is_file() else retained
    if not source.is_file():
        raise Held("no publisher handoff for this release")
    expect = {"project": project, "repository": "https://github.com/" + repository}
    scratch = Path(tempfile.mkdtemp(prefix="publisher-register-")).resolve()
    try:
        archive = scratch / retained.name
        shutil.copyfile(source, archive)
        digest = sha256(archive)
        sidecar = f"{digest}  {retained.name}\n"
        (scratch / "expected").write_text(sidecar)
        try:
            with redirect_stdout(io.StringIO()):
                reader["unpack"](archive, scratch / "expected", scratch / "packet")
        except (OSError, ValueError, tarfile.TarError, EOFError):
            raise Held("the publisher handoff is not a readable packet") from None
        bundle = scratch / "packet/bundle"
        if not bundle.is_dir() or bundle.is_symlink():
            raise Held("the publisher handoff holds no release bundle")
        try:
            evidence = publisher_release.check_bundle(bundle, anchors, expect, version, commit, node, str(rer), scratch)
        except (OSError, subprocess.SubprocessError):
            raise Held("the publisher evidence could not be read") from None
        pin(settings.verifier, folder / REGISTRY, retained, archive, sidecar, tool, version, commit, digest)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return f"{tool} v{version} {commit} publisher packet registered as serving, sha256 {digest}, statement {evidence['statement']}"


def pin(verifier, registry, retained, archive, sidecar, tool, version, commit, digest):
    """Under the registry folder's lock, retain the archive and move serving to it, or change nothing."""
    lock = os.open(registry.parent, os.O_RDONLY)
    added = []
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        before = registry.read_bytes()
        packets = json.loads(before)
        release = packets.setdefault(tool, {"serving": {}, "packets": {}})
        entry = {"commit": commit, "sha256": digest}
        if release["packets"].get(version, entry) != entry:
            raise Held("a different publisher packet is already pinned for this release")
        checksum = retained.with_suffix(".gz.sha256")
        if (retained.exists() and sha256(retained) != digest) or (checksum.exists() and checksum.read_text() != sidecar):
            raise Held("a different publisher archive is already retained for this release")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        history = registry.parent / "history"
        history.mkdir(mode=0o700, exist_ok=True)
        # The exact registry this registration replaced, for a byte-for-byte put-back.
        kept = history / f"{stamp}-{tool}-v{version}.json"
        with kept.open("xb") as stream:
            stream.write(before)
        added.append(kept)
        retained.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not retained.exists():
            write_private(retained, archive.read_bytes())
            added.append(retained)
        if not checksum.exists():
            write_private(checksum, sidecar.encode())
            added.append(checksum)
        release["packets"][version] = entry
        release["serving"] = {"version": version, "commit": commit}
        accepted = False
        try:
            write_private(registry, (json.dumps(packets, indent=2) + "\n").encode())
            accepted = verifies(verifier, tool, version, commit)
        finally:
            if not accepted:
                # Put everything back as it was, whether the verifier refused or could not run.
                write_private(registry, before)
                for path in added:
                    path.unlink(missing_ok=True)
        if not accepted:
            raise Held("the company's verifier refused the registered packet")
    finally:
        os.close(lock)


def paired_rer():
    """The paired starter's node and rer, as the runner's environment names them."""
    node = os.environ.get("RER_STARTER_NODE") or "node"
    try:
        fd = os.open(os.environ["RER_STARTER_SETTINGS"], os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd) as stream:
            return node, json.load(stream).get("rer")
    except (KeyError, OSError, ValueError, AttributeError):
        return node, None


def after_take(company, tool, version, commit):
    """Register right after a take command. A hold keeps the take and is printed with its reason."""
    try:
        print(register(company, tool, version, commit, *paired_rer()))
    except Held as error:
        print(f"{tool} publisher packet held: {error}")
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        print(f"{tool} publisher packet held: the registry or packet store is unavailable")


if __name__ == "__main__":
    if len(sys.argv) != 5 or not TAG.fullmatch(sys.argv[3]):
        sys.exit("usage: publisher_register.py COMPANY TOOL TAG COMMIT")
    company, tool, tag, commit = sys.argv[1:]
    try:
        print(register(Path(company), tool, tag[1:], commit, *paired_rer()))
    except Held as error:
        sys.exit(f"{tool} publisher packet held: {error}")
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        sys.exit(f"{tool} publisher packet held: the registry or packet store is unavailable")
