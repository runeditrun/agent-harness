"""Authenticate one release's publisher statement from the packet the company retains.

Any tool's door can use this before it admits a capability. The company's own
`publisher_putback` verifier (the one the command guard runs before a roll) opens
the retained bytes against its independent pin and serving identity. The paired
rer then checks the publisher's signature and every statement file against the
company's publisher anchors. Nothing here reads a version or tag as evidence.
"""

import base64
import binascii
import contextlib
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile


ENVELOPE = "rer-release.dsse.json"
SOURCE = "public-source.tar"
MEMBER_LIMIT = 1024 * 1024


class Held(ValueError):
    """Publisher evidence is absent or does not match. The words are safe to log."""


def company_path(company, value, words):
    if not isinstance(value, str) or not value:
        raise Held(words)
    return company / Path(value).expanduser()


@contextlib.contextmanager
def verified(company, tool, version, commit, expect, node, rer):
    """Yield (evidence, bundle) while the verified packet stays open in private scratch.

    `expect` holds the signed statement fields this release must carry, such as
    its project and repository.
    """
    # rer refuses a path under a symbolic link, which macOS's default scratch is.
    scratch = Path(tempfile.mkdtemp(prefix="publisher-release-")).resolve()
    try:
        try:
            opened = authenticate(company, tool, version, commit, expect, node, rer, scratch)
        except (OSError, subprocess.SubprocessError):
            raise Held("the publisher evidence could not be read") from None
        yield opened
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def authenticate(company, tool, version, commit, expect, node, rer, scratch):
    try:
        policy = json.loads((company / "pass-policy.json").read_bytes())
        named = policy["tools"][tool]["publisher_putback"]
    except (OSError, ValueError, KeyError, TypeError):
        policy, named = {}, None
    verifier = company_path(company, named, "the company names no publisher packet verifier for this tool")
    anchors = company_path(company, policy.get("publisher_anchors"), "the company holds no publisher anchors")
    packet = scratch / "packet"
    opened = subprocess.run(
        [sys.executable, "-IB", str(verifier), tool, version, commit, "--unpack", str(packet)],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600)
    bundle = packet / "bundle"
    if opened.returncode or not bundle.is_dir() or bundle.is_symlink():
        raise Held("the company retains no verified publisher packet for this serving release")
    return check_bundle(bundle, anchors, expect, version, commit, node, rer, scratch), bundle


def check_bundle(bundle, anchors, expect, version, commit, node, rer, scratch):
    """The paired rer verifies the bundle against the anchors, and its statement names this release."""
    environment = {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(scratch), "RER_NO_UPDATE_CHECK": "1"}
    receipt = subprocess.run(
        [node, str(rer), "release", "receipt", "--artifact", str(bundle), "--anchors", str(anchors)],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=600, cwd=scratch, env=environment)
    if receipt.returncode or receipt.stdout.strip() != '{"verdict":"VERIFIED"}':
        raise Held("the publisher signature does not verify for the retained release")
    try:
        # Authenticated above: the signed payload is the statement.
        payload = base64.b64decode(json.loads((bundle / ENVELOPE).read_bytes())["payload"], validate=True)
        statement = json.loads(payload)
    except (OSError, ValueError, KeyError, TypeError, binascii.Error):
        raise Held("the publisher statement is unreadable") from None
    subject = {**expect, "version": version, "tag": "v" + version, "publicCommit": commit}
    if not isinstance(statement, dict) or any(statement.get(field) != value for field, value in subject.items()):
        raise Held("the publisher statement names a different release")
    # rer checked each of these files, and refuses a bundle file the statement does not name.
    files = statement.get("files")
    if not isinstance(files, list) or not all(isinstance(item, dict) and isinstance(item.get("path"), str) for item in files):
        raise Held("the publisher statement lists no signed files")
    return {"statement": hashlib.sha256(payload).hexdigest(), "key": statement.get("keyId"),
            "files": [item["path"] for item in files], "tree": statement.get("publicTree")}


def source_members(bundle, names):
    """Return the named top-level files of the signed source archive, absent ones omitted."""
    wanted = {"./" + name: name for name in names}
    found = {}
    try:
        with tarfile.open(bundle / SOURCE, mode="r|") as archive:
            for member in archive:
                name = wanted.get(member.name)
                if name is None:
                    continue
                if name in found or not member.isreg() or member.size > MEMBER_LIMIT:
                    raise Held("the signed source holds an unusable declaration")
                found[name] = archive.extractfile(member).read()
    except (OSError, tarfile.TarError):
        raise Held("the signed source could not be read") from None
    return found
