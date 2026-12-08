#!/usr/bin/env python3
"""Wake the company manager when a watched publisher's signed release proof is green.

A release counts when the publisher's signed notice verifies against the company's publisher_anchors with the paired
rer, and every GitHub run that notice names as its proof is a completed success at the signed identity. A named run
that GitHub no longer keeps (a definite 404, after its retention window) does not hold: the signed notice is the proof. Other runs at
the same commit (a demo or site deploy, a scan) are not evidence about the release a company installs and are not read.
"""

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

# The starter runs Python in isolated mode. Import only from the installed pack.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_notice
from release_github import Held, ProofRuns, RateLimited, save_state


TAG = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
COMMIT = re.compile(r"[0-9a-f]{40}")
REPOSITORY = re.compile(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+")
FIELDS = {
    "tool": re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*"),
    "repository": REPOSITORY,
    "after": TAG,
    # Written by older watch files. The signed notice, not these, selects the proof runs.
    "workflow": re.compile(r"[A-Za-z0-9_-]+\.ya?ml"),
    "event": re.compile(r"[a-z_]+"),
}
REQUIRED = {"tool", "repository", "after"}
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
        if not isinstance(target, dict) or set(target) not in (REQUIRED, set(FIELDS)):
            raise ValueError(f"release target {index} needs {', '.join(sorted(REQUIRED))}")
        for field, value in target.items():
            if not isinstance(value, str) or not FIELDS[field].fullmatch(value):
                raise ValueError(f"invalid {field} in release target {index}")
        if target["tool"] in tools:
            raise ValueError(f"duplicate tool in release target {index}")
        tools.add(target["tool"])
    return targets


def version(tag):
    return tuple(map(int, TAG.fullmatch(tag).groups()))


def remote_refs(repository, pattern):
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
    return tags, peeled


def stable_tags(target):
    tags, peeled = remote_refs(target["repository"], ("v*",))
    if not tags:
        raise ValueError("publisher has no stable vMAJOR.MINOR.PATCH tags")
    return sorted(((tag, peeled.get(tag, sha)) for tag, sha in tags.items()),
                  key=lambda item: version(item[0]), reverse=True)


def verified_release(company, target, tag, sha, runs):
    """The release and its signed proof runs when all are green, else None with the reason logged."""
    tool, repository = target["tool"], target["repository"]
    try:
        tag_object, proofs = release_notice.required_runs(company, repository, tag, sha)
        for proof in proofs:
            run_id = proof["runId"]
            run = runs.at(repository, run_id)
            if run is None:
                # The signed notice is the proof; GitHub deletes runs after its retention window.
                log(f"{tool} {tag} signed proof run {run_id} is no longer kept by GitHub, the signed notice stands")
                continue
            expected = {"id": run_id, "workflow_id": proof["workflowId"], "head_sha": sha,
                        "head_branch": proof["branch"], "event": proof["event"]}
            if (not isinstance(run, dict) or type(run.get("id")) is not int
                    or type(run.get("workflow_id")) is not int
                    or any(not isinstance(run.get(key), dict) for key in ("repository", "head_repository"))):
                raise Held(f"required run {run_id} lacks workflow or repository identity")
            # GitHub may append @ref to the workflow path on its run detail endpoint.
            if (str(run.get("path")).partition("@")[0] != proof["workflowFile"]
                    or any(run.get(key) != value for key, value in expected.items())
                    or any(str(run[key].get("full_name")).lower() != repository.lower()
                           for key in ("repository", "head_repository"))):
                raise Held(f"required run {run_id} does not match the signed identity")
            if run.get("status") != "completed" or run.get("conclusion") != "success":
                raise Held(f"required run {run_id} is {run.get('status')} / {run.get('conclusion')}")
        refs = f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}"
        tags, peeled = remote_refs(repository, refs)
        if tags.get(tag) != tag_object or peeled.get(tag) != sha:
            raise Held("publisher moved or removed the tag during verification")
    except Held as error:
        log(f"{tool} {tag} {sha} held, {error}")
        return None
    run_ids = [proof["runId"] for proof in proofs]
    log(f"{tool} {tag} {sha} green, signed proof runs {', '.join(map(str, run_ids))}")
    return tag, sha, f"https://github.com/{repository}/actions/runs/{run_ids[0]}", run_ids


def green_release(company, target, tags, last, runs):
    tool, repository = target["tool"], target["repository"]
    for tag, sha in tags:
        if version(tag) <= version(target["after"]):
            break
        if last.get("repository") == repository and version(tag) <= version(last["tag"]):
            if tag == last["tag"] and sha != last["commit"]:
                log(f"{tool} {tag} held, publisher moved a tag already delivered")
            break
        release = verified_release(company, target, tag, sha, runs)
        if release is not None:
            return release
    return None


def poll(company, agent, targets, state):
    delivered = json.loads(state.read_text()) if state.exists() else {}
    runs = ProofRuns(state.with_name(".release-proof-runs.json"))
    runner = company / "pack/skills/manage-on-schedule/run-pass.sh"
    failed = False
    with ThreadPoolExecutor(max_workers=4) as pool:
        candidates = [(target, pool.submit(stable_tags, target)) for target in targets]
        for target, candidate in candidates:
            tool, repository = target["tool"], target["repository"]
            try:
                release = green_release(company, target, candidate.result(), delivered.get(tool, {}), runs)
                if release is None:
                    continue
                tag, sha, run_url, run_ids = release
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
                save_state(state, delivered)
                runs.forget(repository, run_ids)
                log(f"{tool} {tag} delivered to the manager ({run_url})")
            except RateLimited as error:
                log(f"{tool} waiting for GitHub rate limit reset at {error}")
                break
            except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError) as error:
                failed = True
                log(f"{tool} check failed ({error})")
    runs.save()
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
