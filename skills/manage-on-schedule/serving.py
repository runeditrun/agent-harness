"""What the company's own deployment of a tool serves now.

The one serving readback for publisher packets. `starter/serving-deployment.mjs` reads
the tool's settled deploy owner record and the Worker that answers at its origin, and
passes only when the Worker reports that same deployment. Nothing here reads a tag, a
disposition or a retained packet as evidence of what serves.
"""

import json
from pathlib import Path
import subprocess

from publisher_release import Held, company_path

# The fields that identify one deployment, as a take records them.
DEPLOYMENT = ("origin", "sourceSha", "versionId", "fingerprint")
# HappyToHelp's record is the one its protected starter selection already names.
STARTER_SELECTED = {"happytohelp": "happyToHelpRelease"}
MISSING = {
    "record": "the tool's deploy owner record is absent, not private or not a settled claimed deployment",
    "health": "the Worker's health could not be read at the deploy record's origin",
    "deployment": "the Worker that answers is not the deployment the company's deploy record names",
    "release": "the Worker's health names no release version and source commit",
}


def record_path(company, tool, entry, config):
    """The tool's deploy owner record: `.rer/deploy/<environment>.json` in its deploy checkout."""
    if tool in STARTER_SELECTED:
        selection = config.get(STARTER_SELECTED[tool]) if isinstance(config, dict) else None
        named = selection.get("stateFile") if isinstance(selection, dict) else None
        return company_path(company, named, "the starter selects no deploy owner record for this tool")
    named = entry.get("deploy_state") if isinstance(entry, dict) else None
    return company_path(company, named, "the company's pass policy names no deploy_state for this tool")


def observe(record, node):
    """Return the release and deployment the Worker serves now, or raise Held with what is missing."""
    script = Path(__file__).resolve().parents[2] / "starter/serving-deployment.mjs"
    try:
        done = subprocess.run([node, str(script), str(record)], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=90)
        seen = json.loads(done.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise Held("the serving readback could not run") from None
    if not isinstance(seen, dict) or done.returncode or "held" in seen:
        raise Held(MISSING.get(seen.get("held") if isinstance(seen, dict) else None, MISSING["health"]))
    if not all(isinstance(seen.get(field), str) and seen[field] for field in ("version", "sourceCommit", *DEPLOYMENT)):
        raise Held(MISSING["release"])
    return seen


def deployment(value):
    """The deployment a readback or a take row names, or None."""
    if not isinstance(value, dict) or not all(isinstance(value.get(field), str) for field in DEPLOYMENT):
        return None
    return {field: value[field] for field in DEPLOYMENT}


def require(seen, version, commit):
    """Raise Held unless the Worker serves exactly this release."""
    if (seen["version"], seen["sourceCommit"]) == (version, commit):
        return
    if seen["version"] == version and not seen.get("declared"):
        raise Held(f"the Worker serves v{version} from revision {seen['sourceCommit']} and its health declares "
                   "no publisher release.sourceCommit, so the publisher commit it was built from is unknown")
    raise Held(f"the Worker serves v{seen['version']} {seen['sourceCommit']}, not this release")
