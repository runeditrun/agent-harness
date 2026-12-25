"""Read the desktop's current catalogue choices and installed versions through its paired launcher."""

import json
import os
import re
import subprocess

from release_state import TAG, version


GITHUB = re.compile(r"https://github\.com/([A-Za-z0-9-]+/[A-Za-z0-9_][A-Za-z0-9_.-]*)")


class Stopped(Exception):
    pass


def call(company, tool):
    try:
        result = subprocess.run([
            os.environ["RER_STARTER_NODE"], os.environ["RER_STARTER_RER"], "business", "call", tool, "--json",
        ], cwd=company, stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=30)
        answer = json.loads(result.stdout)
    except (KeyError, OSError, subprocess.SubprocessError, ValueError):
        raise ValueError(f"paired {tool} failed") from None
    if not isinstance(answer, dict) or "status" in answer or "code" in answer:
        raise ValueError(f"invalid {tool} reply")
    return answer


def handover(company):
    if os.environ.get("RER_RELEASE_LAUNCHER_READY") == "no":
        raise ValueError("release checks wait for the launcher")
    current = call(company, "read_handover")
    if current.get("stopped") is True:
        raise Stopped
    # Under Pause a session at work goes on, and only that one asks here.
    paused = "stopped" in current and current["stopped"] is None and isinstance(current.get("starts_paused"), dict)
    if not (current.get("stopped") is False or paused):
        raise ValueError("read_handover did not confirm management is running")
    return current


def targets(company):
    current = handover(company)
    if not isinstance(current.get("wanted"), list):
        raise ValueError("read_handover did not list choices")
    repositories = {}
    for choice in current["wanted"]:
        if not isinstance(choice, dict) or choice.get("selection_held"):
            continue
        tool, url = choice.get("listing"), choice.get("repository")
        if not isinstance(tool, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", tool):
            continue
        if current.get("catalogue") != "fresh":
            raise ValueError("release choices need a fresh catalogue")
        match = isinstance(url, str) and GITHUB.fullmatch(url)
        if match:
            repositories[tool] = match[1]
    if not repositories:
        return []

    apps = call(company, "installations.list").get("apps")
    if not isinstance(apps, list):
        raise ValueError("installations.list did not list apps")
    # Multiple installed copies can lag independently. Ignore the advertised catalogue version.
    oldest = {}
    for app in apps:
        if not isinstance(app, dict) or app.get("held"):
            continue
        row = app.get("reported", app)
        if not isinstance(row, dict) or row.get("open") is False or row.get("held"):
            continue
        check = row.get("agent_check")
        if isinstance(check, dict) and check.get("answered") is False:
            continue
        tool, running = row.get("listing", row.get("app")), row.get("version")
        if not isinstance(tool, str) or tool not in repositories or not isinstance(running, str):
            continue
        tag = "v" + running.removeprefix("v")
        if TAG.fullmatch(tag) and (tool not in oldest or version(tag) < version(oldest[tool])):
            oldest[tool] = tag
    return [{"tool": tool, "repository": repositories[tool], "after": tag} for tool, tag in oldest.items()]
