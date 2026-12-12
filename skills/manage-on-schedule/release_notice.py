"""Resolve the GitHub Actions proof named by an authenticated public release."""

import base64
from functools import cache
import gzip
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import zlib

from release_github import Held, RateLimited, read


def site_document(archive, tag):
    # Never extract files or follow links from the public asset. Bound inflation
    # before tarfile reads any extended headers from this unauthenticated archive.
    with gzip.GzipFile(fileobj=io.BytesIO(archive)) as compressed:
        limit = 64 * 1024 * 1024
        contents = compressed.read(limit + 1)
    if len(contents) > limit:
        raise Held("publisher site archive exceeds the read limit")
    with tarfile.open(fileobj=io.BytesIO(contents), mode="r:") as site:
        path = re.compile(r"site/[^/]+/" + re.escape(tag[1:]) + r"/release\.json")
        found = None
        for member in site:
            if path.fullmatch(member.name):
                if found or not member.isfile() or member.size > 1024 * 1024:
                    raise Held("publisher site has an ambiguous or unusable release document")
                found = member.name, site.extractfile(member).read()
        if not found:
            raise Held("publisher site has no release document")
        return found


@cache
def public_keys():
    # One snapshot for this watcher invocation, never reused by a later pass.
    try:
        data, _ = read("https://runeditrun.com/agents/release-keys.json", 1024 * 1024)
    except (OSError, ValueError, RateLimited):
        raise Held("public publisher keys unavailable") from None
    return base64.b64encode(data).decode("ascii")


def anchors_at(company):
    desktop = os.environ.get("RER_DESKTOP_AGENT") == "1"
    try:
        policy = json.loads((company / "pass-policy.json").read_bytes())
    except FileNotFoundError:
        if not desktop:
            raise Held("the company has no pass-policy.json naming its publisher_anchors") from None
        policy = {}
    if desktop and isinstance(policy, dict) and "publisher_anchors" not in policy:
        return None
    anchor = policy.get("publisher_anchors") if isinstance(policy, dict) else None
    if not isinstance(anchor, str) or not anchor:
        raise Held("pass-policy.json names no publisher_anchors")
    path = company / anchor
    if not path.is_file():
        raise Held(f"the publisher anchors {anchor} are missing")
    return path


def verify(company, repository, tag, sha, path, document, envelope):
    anchors = anchors_at(company)
    node, rer = os.environ.get("RER_STARTER_NODE"), os.environ.get("RER_STARTER_RER")
    if not node or not rer:
        raise Held("the starter gave the watcher no paired rer (RER_STARTER_NODE, RER_STARTER_RER)")
    packed = {key: base64.b64encode(data).decode("ascii")
              for key, data in (("document", document), ("envelope", envelope))}
    if anchors is None:
        packed["publicKeys"] = public_keys()
    result = subprocess.run([
        node, str(Path(__file__).with_name("release-notice.mjs")), rer,
        str(anchors or ""), "https://github.com/" + repository, tag, sha, path,
    ], input=json.dumps(packed), text=True, capture_output=True, timeout=15,
        env={"PATH": os.defpath}, cwd=company)
    if result.returncode:
        code = result.stderr.strip()[-60:] or f"exit {result.returncode}"
        raise Held(f"publisher signature, release subject or document digest did not verify ({code})")
    return json.loads(result.stdout)


def unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise Held("signed release document repeats a field")
    return obj


def workflow_gates(document, signed, repository, tag, sha):
    provenance = document["provenance"]
    if (document["release"] != tag[1:] or document["project"] != signed["project"]
            or provenance["kind"] != "publisher-release" or provenance["tag"] != tag
            or str(provenance["repository"]).lower() != "https://github.com/" + repository
            or provenance["revision"] != sha or provenance["tree"] != signed["tree"]):
        raise Held("signed release provenance names a different subject")
    gates = provenance["gates"]
    if not isinstance(gates, dict) or not isinstance(gates.get("verify"), dict):
        raise Held("signed release lacks its primary workflow gate")
    if gates["verify"].get("status") != "PASS" or gates["verify"].get("conclusion") != "success":
        raise Held("signed release lacks a successful primary workflow gate")
    # rer produces one primary GitHub gate, 'verify'. Additional workflow gates
    # use the same run identity and are all required. publishCheck is the scan.
    proofs = []
    for name in ["verify", *(name for name in gates if name != "verify")]:
        gate = gates[name]
        if not isinstance(gate, dict):
            raise Held("signed release contains an unusable gate")
        if name == "publishCheck":
            if gate["status"] != "PASS" or gate["findings"] != 0 or "provider" in gate or "runId" in gate:
                raise Held("signed publication scan is unusable")
            continue
        if (gate.get("status", "PASS") != "PASS" or gate.get("conclusion", "success") != "success"):
            raise Held("signed release records an unsuccessful workflow gate")
        if (gate["provider"] != "github" or str(gate["repository"]).lower() != repository or gate["commit"] != sha
                or type(gate["workflowId"]) is not int or gate["workflowId"] <= 0
                or type(gate["runId"]) is not int or gate["runId"] <= 0
                or not re.fullmatch(r"\.github/workflows/[^/]+\.ya?ml", gate["workflowFile"])
                or not isinstance(gate["branch"], str) or not gate["branch"]
                or not isinstance(gate["event"], str) or not gate["event"]):
            raise Held("signed workflow gate lacks a matching run identity")
        proofs.append(gate)
    return proofs


def required_runs(company, repository, tag, sha, metadata):
    repository = repository.lower()
    meta, _ = metadata.read(f"/repos/{repository}/releases/tags/{tag}")
    release = json.loads(meta)
    if not isinstance(release, dict) or release.get("tag_name") != tag or release.get("draft") is not False or release.get("prerelease") is not False:
        raise Held("publisher has not promoted the full release at this tag")
    assets = f"https://github.com/{repository}/releases/download/{tag}"
    envelope, _ = read(f"{assets}/rer-release.dsse.json", 65536)
    archive, _ = read(f"{assets}/rer-release-site.tar.gz", 32 * 1024 * 1024)
    try:
        path, document = site_document(archive, tag)
        signed = verify(company, repository, tag, sha, path, document, envelope)
        release = json.loads(document, object_pairs_hook=unique_fields)
        return signed["tagObject"], workflow_gates(release, signed, repository, tag, sha)
    except Held:
        raise
    except (KeyError, TypeError, ValueError, EOFError, OSError, zlib.error, tarfile.TarError, subprocess.SubprocessError):
        raise Held("publisher notice, paired verifier or signed workflow declaration is unavailable") from None
