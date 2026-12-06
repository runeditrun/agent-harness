"""Keep the company's protected publisher-packet registry on the release each tool serves now.

One path for every tool, run by the pass runner itself. A release's packet becomes the
serving entry only when all of this holds:

- the runner reads the tool's deployment back now (`serving.py`): the Worker that answers
  is the deployment the company's deploy owner record names, and it serves this version
  and publisher commit;
- the manager's take of that release is final. HappyToHelp's take must record that same
  deployment; for every other tool the runner's readback is recorded on the take;
- the publisher's handoff archive opens with the company's own store reader and the paired
  rer verifies its bundle against the company's publisher anchors, for this tool's project,
  repository, version, tag and commit.

A take row, a tag or a correctly signed packet for a release that no longer serves
changes nothing. The archive is then retained under its own SHA-256, the registry's
serving entry moves to it and the company's own verifier must pass the result. Anything
else leaves the registry as it was and holds the tool with its reason.

    python3 -IB pack/skills/manage-on-schedule/publisher_register.py SETTINGS NODE

The runner runs this in the company folder at the end of each manager pass. It exits 0
when nothing is held and 79 when a registration is held.
"""

from contextlib import contextmanager, redirect_stdout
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
from publisher_release import ENVELOPE, Held, company_path
from release_state import COMMIT, TAG, UTC, Dispositions, manager_pass
import serving

REGISTRY = "publisher-packets.json"
PENDING = ".publisher-packets.pending.json"
HELD = 79
# HappyToHelp registers from its own take at pass end, before its draft admission.
OWN_TAKE = {"happytohelp"}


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


def taken(company, tool, repository, seen):
    """The manager's final take of the serving release, for the deployment that serves now."""
    dispositions = Dispositions(company / "passes")
    key = Dispositions.key(tool, repository, "v" + seen["version"])
    now = serving.deployment(seen)
    missing = Held(f"no take records the serving release v{seen['version']} {seen['sourceCommit']}" + (
        "" if seen.get("declared") else " (the revision the Worker was deployed from; its health declares no publisher release)"))
    if tool not in OWN_TAKE:
        # The runner's readback is this take's serving observation, so a return or a
        # redeploy of a release the manager took needs no second take.
        if dispositions.observed(key, seen["sourceCommit"], now) is None:
            raise missing
        return
    row = dispositions.read().get(key)
    if not (isinstance(row, dict) and row.get("taken") is True and row.get("commit") == seen["sourceCommit"]
            and row.get("retry_at") is None):
        raise missing
    if serving.deployment(row.get("serving")) != now:
        raise Held("the take records another deployment than the one that serves now; "
                   "repeat the take for the release that serves")


def coverage(packet, signed):
    """Split the opened archive into the files the publisher signed and every other member."""
    signed = {"bundle/" + path for path in signed}
    outside = []
    for path in sorted(packet.rglob("*")):
        if path.is_dir() and not path.is_symlink():
            continue
        if path.is_symlink() or not path.is_file():
            raise Held("the publisher handoff holds a member that is not a plain file")
        name = path.relative_to(packet).as_posix()
        if name not in signed and name != "bundle/" + ENVELOPE:
            outside.append({"path": name, "sha256": sha256(path), "size": path.stat().st_size})
    return sorted(signed), outside


def names(registry, tool, version, commit):
    """The registry already names this release as serving, with a packet pinned for its commit.

    The company's verifier opens those bytes before every roll and every admission; a pass
    that changes nothing does not unpack them again.
    """
    try:
        release = json.loads(registry.read_bytes())[tool]
        return (release["serving"] == {"version": version, "commit": commit}
                and release["packets"][version]["commit"] == commit)
    except (OSError, ValueError, KeyError, TypeError):
        return False


@contextmanager
def locked(folder):
    lock = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield
    finally:
        os.close(lock)


def undo(registry):
    """Put back a registration that was interrupted before the company's verifier accepted it."""
    journal = registry.with_name(PENDING)
    try:
        pending = json.loads(journal.read_bytes())
    except FileNotFoundError:
        return
    kept = registry.parent / "history" / pending["before"]
    if kept.is_file():
        write_private(registry, kept.read_bytes())
    for path in pending["added"]:
        Path(path).unlink(missing_ok=True)
    journal.unlink()


def register(company, tool, node, config, expect=None):
    """Register the packet of the release `tool` serves now, or raise Held with the reason.

    Returns (changed, words). `config` is the paired starter's settings. `expect` is the
    (version, commit) a caller already took; the Worker must serve exactly that.
    """
    company = Path(company).resolve()
    try:
        manager_pass(company)
    except ValueError:
        raise Held("a publisher packet registers only inside the company's own manager pass") from None
    settings = Company(company, tool)
    seen = serving.observe(serving.record_path(company, tool, settings.entry, config), node)
    if expect is not None:
        serving.require(seen, *expect)
    version, commit = seen["version"], seen["sourceCommit"]
    if not TAG.fullmatch("v" + version) or not COMMIT.fullmatch(commit):
        raise Held(serving.MISSING["release"])
    folder = settings.verifier.parent
    registry = folder / REGISTRY
    with locked(folder):
        undo(registry)
        if names(registry, tool, version, commit):
            return False, f"{tool} v{version} {commit} publisher packet already registered as serving"
    repository = settings.repository()
    taken(company, tool, repository, seen)
    project = settings.entry.get("publisher_project")
    if not isinstance(project, str) or not project:
        raise Held("the company names no publisher project for this tool")
    anchors = settings.path("publisher_anchors", "the company holds no publisher anchors")
    rer = config.get("rer") if isinstance(config, dict) else None
    if not isinstance(rer, str) or not os.path.isabs(rer):
        raise Held("the paired rer is unavailable")
    try:
        reader = runpy.run_path(str(folder / ".tools/putback.py"))
        retained = Path(reader["STORE"]) / tool / f"{version}.tar.gz"
    except (OSError, KeyError, SyntaxError):
        raise Held("the company's packet store is unavailable") from None
    handoff = settings.path("publisher_handoffs", "the company names no publisher handoff") / tool / f"{version}.tar.gz"
    # A return to a release whose packet is already retained reuses the retained bytes.
    source = handoff if handoff.is_file() else retained
    if not source.is_file():
        raise Held(f"no publisher handoff for v{version} at {handoff}")
    statement = {"project": project, "repository": "https://github.com/" + repository}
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
            evidence = publisher_release.check_bundle(bundle, anchors, statement, version, commit, node, rer, scratch)
        except (OSError, subprocess.SubprocessError):
            raise Held("the publisher evidence could not be read") from None
        # A Worker that declares no publisher release was observed by its deployed revision alone.
        # Where the deploy record keeps that revision's tree, it must be the tree the publisher signed.
        if not seen.get("declared") and seen.get("sourceTree") and seen["sourceTree"] != evidence["tree"]:
            raise Held("the deployed source tree differs from the tree the publisher signed")
        signed, outside = coverage(scratch / "packet", evidence["files"])
        cover = {"tool": tool, "version": version, "commit": commit, "archive_sha256": digest,
                 "statement_sha256": evidence["statement"], "key": evidence["key"],
                 "serving": serving.deployment(seen), "publisher_signed": signed, "outside_signature": outside}
        pin(settings.verifier, registry, retained, archive, sidecar, tool, version, commit, digest, cover)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return True, (f"{tool} v{version} {commit} publisher packet registered as serving, sha256 {digest}, "
                  f"statement {evidence['statement']}; the publisher signed {len(signed)} files, "
                  f"{len(outside)} other members are pinned by digest only")


def pin(verifier, registry, retained, archive, sidecar, tool, version, commit, digest, cover):
    """Under the registry folder's lock, retain the archive and move serving to it, or change nothing."""
    with locked(registry.parent):
        undo(registry)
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
        # The exact registry this registration replaced, for a byte-for-byte put-back, and beside
        # it which members of the registered archive the publisher signed.
        kept = history / f"{stamp}-{tool}-v{version}.json"
        covered = history / f"{stamp}-{tool}-v{version}.coverage.json"
        if kept.exists() or covered.exists():
            raise Held("another registration of this release is being recorded; it settles on the next pass")
        added = [kept, covered] + [path for path in (retained, checksum) if not path.exists()]
        # Until the company's verifier accepts the result, this journal undoes every step.
        write_private(registry.with_name(PENDING), json.dumps({"before": kept.name, "added": [str(path) for path in added]}).encode())
        try:
            write_private(kept, before)
            write_private(covered, (json.dumps(cover, indent=2) + "\n").encode())
            retained.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if retained in added:
                write_private(retained, archive.read_bytes())
            if checksum in added:
                write_private(checksum, sidecar.encode())
            release["packets"][version] = entry
            release["serving"] = {"version": version, "commit": commit}
            write_private(registry, (json.dumps(packets, indent=2) + "\n").encode())
            accepted = verifies(verifier, tool, version, commit)
        except BaseException:
            undo(registry)
            raise
        if not accepted:
            undo(registry)
            raise Held("the company's verifier refused the registered packet")
        registry.with_name(PENDING).unlink()


def stamp():
    return datetime.now(timezone.utc).strftime(UTC)


def settle(company, node, config):
    """At the end of a manager pass, register the packet of each tool's serving take. Return the held count."""
    try:
        tools = json.loads((company / "pass-policy.json").read_bytes())["tools"]
    except (OSError, ValueError, KeyError, TypeError):
        return 0
    held = 0
    for tool, entry in tools.items() if isinstance(tools, dict) else ():
        if tool in OWN_TAKE or not isinstance(entry, dict) or "publisher_putback" not in entry:
            continue
        try:
            changed, words = register(company, tool, node, config)
            if changed:
                print(stamp(), words, flush=True)
        except Held as error:
            held += 1
            print(stamp(), f"{tool} publisher packet held: {error}", flush=True)
        except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
            held += 1
            print(stamp(), f"{tool} publisher packet held: the registry or packet store is unavailable", flush=True)
    return held


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: publisher_register.py SETTINGS NODE")
    try:
        fd = os.open(sys.argv[1], os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd) as stream:
            starter = json.load(stream)
    except (OSError, ValueError):
        sys.exit("publisher packets held: the paired starter settings are unavailable")
    sys.exit(HELD if settle(Path.cwd(), sys.argv[2], starter) else 0)
