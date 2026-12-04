#!/usr/bin/env python3
"""Wake the company manager when a configured public publisher verifies a newer tag."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener


TAG = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
COMMIT = re.compile(r"[0-9a-f]{40}")
REPOSITORY = re.compile(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+")
WORKFLOW = re.compile(r"[A-Za-z0-9_-]+\.ya?ml")
FIELDS = {
    "tool": re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*"),
    "repository": REPOSITORY,
    "workflow": WORKFLOW,
    "event": re.compile(r"[a-z_]+"),
    "after": TAG,
}
PUBLIC_HTTP = build_opener(ProxyHandler({}))
BUSY = 75


def log(words):
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"{timestamp} release watch: {words}", flush=True)


def targets_at(company):
    config = company / "release-watch.json"
    targets = json.loads(config.read_text())
    if not isinstance(targets, list) or not targets:
        raise ValueError(f"{config} must contain a nonempty array of release targets")
    tools = set()
    for index, target in enumerate(targets, 1):
        if not isinstance(target, dict) or target.keys() != FIELDS.keys():
            raise ValueError(f"release target {index} needs {', '.join(FIELDS)}")
        for field, pattern in FIELDS.items():
            value = target[field]
            if not isinstance(value, str) or not pattern.fullmatch(value):
                raise ValueError(f"invalid {field} in release target {index}")
        if target["tool"] in tools:
            raise ValueError(f"duplicate tool in release target {index}")
        tools.add(target["tool"])
    return targets


def version(tag):
    return tuple(map(int, TAG.fullmatch(tag).groups()))


def remote_tags(repository, pattern):
    # Ignore the company's Git config, URL rewrites, helpers, netrc, and caller's tokens.
    remote = f"https://github.com/{repository}.git"
    env = {
        "PATH": os.environ.get("PATH", os.defpath), "HOME": "/var/empty",
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C",
    }
    refs = subprocess.run(
        ["git", "-c", "http.followRedirects=false", "ls-remote", "--tags", remote, *pattern],
        check=True, capture_output=True, text=True, timeout=15, cwd="/", env=env,
    ).stdout
    tags, peeled = {}, {}
    for line in refs.splitlines():
        sha, ref = line.split("\t", 1)
        name = ref.removeprefix("refs/tags/")
        tag = name.removesuffix("^{}")
        if TAG.fullmatch(tag) and COMMIT.fullmatch(sha):
            (peeled if name != tag else tags)[tag] = sha
    return {tag: peeled.get(tag, sha) for tag, sha in tags.items()}


def stable_tags(target):
    tags = remote_tags(target["repository"], ("v*",))
    if not tags:
        raise ValueError("publisher has no stable vMAJOR.MINOR.PATCH tags")
    return sorted(tags.items(), key=lambda item: version(item[0]), reverse=True)


def workflow_runs(repository, sha):
    runs = []
    for page in range(1, 11):
        query = urlencode({"head_sha": sha, "per_page": 100, "page": page})
        endpoint = f"https://api.github.com/repos/{repository}/actions/runs?{query}"
        request = Request(endpoint, headers={"Accept": "application/vnd.github+json"})
        with PUBLIC_HTTP.open(request, timeout=15) as response:
            result = json.load(response)
        batch = result["workflow_runs"]
        total = result["total_count"]
        if not isinstance(batch, list) or type(total) is not int or not 0 <= total <= 1000:
            raise ValueError("publisher run listing could not be verified")
        runs.extend(batch)
        if len(runs) == total and len({run["id"] for run in runs}) == total:
            return runs
        if len(batch) != 100:
            break
    raise ValueError("publisher run listing was incomplete")


def verdict(target, tag, sha):
    runs = workflow_runs(target["repository"], sha)
    if any(run.get("head_sha") != sha for run in runs):
        raise ValueError("publisher returned a run for another commit")
    for run in runs:
        if run.get("status") == "completed" and run.get("conclusion") != "success":
            return f"held, run {run['id']} concluded {run.get('conclusion')}", None
    workflow_path = f".github/workflows/{target['workflow']}"
    publisher = [run for run in runs if (
        run.get("path", "").partition("@")[0] == workflow_path
        and run.get("head_branch") == tag
        and run.get("event") == target["event"]
        and (run.get("head_repository") or {}).get("full_name", "").lower() == target["repository"].lower()
    )]
    if not publisher:
        return "pending publisher verify run at the tag", None
    if any(run.get("status") != "completed" for run in runs):
        return "pending workflow completion", None
    run_id = max(run["id"] for run in publisher)
    if type(run_id) is not int or run_id < 1:
        raise ValueError("publisher returned an invalid verify run ID")
    return "green", f"https://github.com/{target['repository']}/actions/runs/{run_id}"


def save_delivery(path, delivered):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as output:
        scratch = Path(output.name)
        try:
            json.dump(delivered, output)
            output.flush()
            os.replace(scratch, path)
        finally:
            scratch.unlink(missing_ok=True)


def new_green_release(target, tags, last):
    tool, repository = target["tool"], target["repository"]
    for tag, sha in tags:
        if version(tag) <= version(target["after"]):
            break
        if last.get("repository") == repository and version(tag) <= version(last["tag"]):
            if tag == last["tag"] and sha != last["commit"]:
                log(f"{tool} {tag} held, publisher moved a tag already delivered")
            break
        message, run_url = verdict(target, tag, sha)
        log(f"{tool} {tag} {sha} {message}")
        if run_url is None:
            continue
        tag_refs = f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}"
        if remote_tags(repository, tag_refs).get(tag) != sha:
            log(f"{tool} {tag} held, publisher moved or removed the tag during verification")
            continue
        return tag, sha, run_url
    return None


def poll(company, agent, targets, state):
    delivered = json.loads(state.read_text()) if state.exists() else {}
    runner = company / "pack/skills/manage-on-schedule/run-pass.sh"
    failed = False
    with ThreadPoolExecutor(max_workers=4) as pool:
        candidates = [(target, pool.submit(stable_tags, target)) for target in targets]
        for target, candidate in candidates:
            tool, repository = target["tool"], target["repository"]
            try:
                release = new_green_release(target, candidate.result(), delivered.get(tool, {}))
                if release is None:
                    continue
                tag, sha, run_url = release
                result = subprocess.run([
                    "/bin/bash", str(runner), str(company), agent, "--user",
                    "--release", tool, repository, tag, sha, run_url,
                ]).returncode
                if result == BUSY:
                    log(f"{tool} {tag} waiting for the running manager pass")
                    break
                if result != 0:
                    raise ValueError(f"manager pass exited {result}")
                delivered[tool] = {"repository": repository, "tag": tag, "commit": sha}
                save_delivery(state, delivered)
                log(f"{tool} {tag} delivered to the manager ({run_url})")
            except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError) as error:
                failed = True
                log(f"{tool} check failed ({error})")
    return int(failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("company", type=Path)
    parser.add_argument("agent", nargs="?", choices=("claude", "codex"), default="claude")
    parser.add_argument("--check-config", action="store_true")
    args = parser.parse_args()
    company = args.company.resolve()
    try:
        targets = targets_at(company)
        if args.check_config:
            return 0
        os.umask(0o077)
        passes = company / "passes"
        passes.mkdir(exist_ok=True)
        with (passes / ".release-watch.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return 0
            return poll(company, args.agent, targets, passes / "release-watch.json")
    except (OSError, ValueError) as error:
        log(f"check failed ({error})")
        return 1


if __name__ == "__main__":
    sys.exit(main())
