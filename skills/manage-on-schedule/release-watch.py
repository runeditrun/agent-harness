#!/usr/bin/env python3
"""Find verified releases and holds that are due for the weekly sitting or an immediate-intake pass.

A release counts when the publisher's signed notice verifies against the company's or site's publisher keys with the paired
rer, and every GitHub run that notice names as its proof is a completed success at the signed identity. A named run
that GitHub no longer keeps (a definite 404, after its retention window) does not hold: the signed notice is the proof. Other runs at
the same commit (a demo or site deploy, a scan) are not evidence about the release a company installs and are not read.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys

# The starter runs Python in isolated mode. Import only from the installed pack.
sys.dont_write_bytecode = True  # the harness is read-only data: a compiled file in it reads as a change
sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_desktop
import release_notice
from release_github import Held, Metadata, ProofRuns, RateLimited
from release_state import COMMIT, REPOSITORY, TAG, TOOL, Dispositions, deliveries, due, version


FIELDS = {
    "tool": TOOL,
    "repository": REPOSITORY,
    "after": TAG,
    # Written by older watch files. The signed notice, not these, selects the proof runs.
    "workflow": re.compile(r"[A-Za-z0-9_-]+\.ya?ml"),
    "event": re.compile(r"[a-z_]+"),
}
REQUIRED = {"tool", "repository", "after"}
BUSY = 75
EXHAUSTED = 76
LAUNCHER_DEFERRED = 78
DECIDED = 77


def log(words, file=None):
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"{timestamp} release watch: {words}", file=file, flush=True)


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
        tag_object, proofs = release_notice.required_runs(company, repository, tag, sha, runs.metadata)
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


def green_releases(company, target, tags, last, dispositions, runs, daily=False):
    tool, repository = target["tool"], target["repository"]
    now = datetime.now(timezone.utc)
    same_publisher = last.get("repository", "").lower() == repository
    if same_publisher:
        Dispositions.matching(dispositions, tool, **last)
    # A later delivery advances the checkpoint independently of any outstanding holds.
    for tag, sha in tags:
        if not daily and version(tag) <= version(target["after"]):
            break
        disposition = dispositions.get(Dispositions.key(tool, repository, tag))
        if disposition is None:
            continue
        if disposition["commit"] != sha:
            log(f"{tool} {tag} held, publisher moved a tag with a recorded disposition")
        elif due(disposition, sha, now):
            release = verified_release(company, target, tag, sha, runs)
            if release is not None:
                yield release

    for tag, sha in tags:
        if version(tag) <= version(target["after"]):
            break
        if same_publisher and version(tag) <= version(last["tag"]):
            moved = tag == last["tag"] and sha != last["commit"]
            if moved:
                log(f"{tool} {tag} held, publisher moved a tag already delivered")
            # A former wake acknowledged delivery, even when its manager left no decision.
            if not daily or moved or tag != last["tag"]:
                break
        disposition = dispositions.get(Dispositions.key(tool, repository, tag))
        if disposition is not None:
            # Once a later release is final, older fresh tags are not updates.
            if daily and disposition["retry_at"] is None:
                break
            continue
        release = verified_release(company, target, tag, sha, runs)
        if release is not None:
            yield release
            break


def poll(company, agent, targets, state, defer_passes=False, daily_output=None):
    waiting = False
    delivered = deliveries(state)
    targets = [dict(target, repository=target["repository"].lower()) for target in targets]
    dispositions = Dispositions(state.parent)
    daily = daily_output is not None
    cache = ".release-proof-daily.json" if daily else ".release-proof-runs.json"
    runs = ProofRuns(state.with_name(cache), Metadata(company))
    runner = company / "pack/skills/manage-on-schedule/run-pass.sh"
    failed = False
    with ThreadPoolExecutor(max_workers=4) as pool:
        candidates = [(target, pool.submit(stable_tags, target)) for target in targets]
        for target, candidate in candidates:
            tool, repository = target["tool"], target["repository"]
            try:
                last = delivered.get(tool, {})
                releases = green_releases(company, target, candidate.result(), last, dispositions.read(), runs, daily)
                if daily:
                    for tag, sha, run_url, _ in releases:
                        print(f"{tool} {repository} {tag} {sha} {run_url}", file=daily_output)
                    continue
                release = next(releases, None)
                if release is None:
                    continue
                tag, sha, run_url, run_ids = release
                if defer_passes:
                    waiting = True
                    continue
                delivery = {"repository": repository, "tag": tag, "commit": sha}
                with dispositions.dispatch(tool, delivery):
                    result = subprocess.run([
                        "/bin/bash", str(runner), str(company), agent, "--user",
                        "--release", tool, repository, tag, sha, run_url,
                    ]).returncode
                    if result == 0:
                        decision = dispositions.acknowledge(tool, delivery)
                if result == LAUNCHER_DEFERRED:
                    runs.save()
                    return LAUNCHER_DEFERRED
                if result == EXHAUSTED:
                    defer_passes = waiting = True
                    continue
                if result == BUSY:
                    log(f"{tool} {tag} waiting for the running manager pass")
                    break
                if result == DECIDED:
                    log(f"{tool} {tag} runner skipped dispatch")
                    continue
                if result != 0:
                    raise ValueError(f"manager pass exited {result}")
                runs.forget(repository, run_ids)
                log(f"{tool} {tag} delivered to the manager ({run_url})")
                if decision is None:
                    log(f"{tool} {repository} {tag} {sha} no disposition recorded, review manually with --daily-intake")
            except RateLimited as error:
                log(f"{tool} waiting for GitHub rate limit reset at {error}")
                break
            except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError) as error:
                failed = True
                log(f"{tool} check failed ({error})")
    runs.save()
    return EXHAUSTED if waiting else int(failed)


def verify_release(company, repository, tag, expected_commit=None):
    """Check one release, requiring the reviewed commit when recording a decision."""
    if not REPOSITORY.fullmatch(repository) or not TAG.fullmatch(tag):
        raise ValueError("give a public owner/name repository and a stable vMAJOR.MINOR.PATCH tag")
    repository = repository.lower()
    try:
        tags, peeled = remote_refs(repository, (f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}"))
        if tag not in tags:
            raise ValueError("the publisher has no such tag")
        sha = peeled.get(tag, tags[tag])
        if expected_commit is not None and sha != expected_commit:
            raise ValueError("reviewed commit differs from the publisher's tag")
        runs = ProofRuns(company / "passes" / ".release-proof-manual.json", Metadata(company))
        release = verified_release(company, {"tool": repository, "repository": repository}, tag, sha, runs)
    except subprocess.SubprocessError as error:
        raise ValueError(f"could not read the publisher's tags ({type(error).__name__})") from None
    except RateLimited as error:
        raise ValueError(f"GitHub rate limit until {error}") from None
    if expected_commit is None:
        runs.save()
    return 0 if release else 1


def check_release_target(company, targets, tool, repository, tag, sha, dispositions, installed=False):
    target = next((target for target in targets if target["tool"] == tool), None)
    if target is None or not TAG.fullmatch(tag) or not COMMIT.fullmatch(sha):
        raise ValueError("give a watched tool, stable tag and exact commit")
    if not REPOSITORY.fullmatch(repository) or repository.lower() != target["repository"].lower():
        raise ValueError("reviewed repository must match the watched repository for this tool")
    if Dispositions.key(tool, repository, tag) in dispositions.read():
        return  # record checks the original commit under the dispositions lock.
    if version(tag) <= version(target["after"]) and not (installed and tag == target["after"]):
        raise ValueError("release must be newer than the watch baseline")

    if (not dispositions.reviewed(tool, repository, tag, sha)
            and verify_release(company, repository, tag, expected_commit=sha) != 0):
        raise ValueError("could not verify the reviewed release")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("company", type=Path)
    parser.add_argument("agent", nargs="?", choices=("claude", "codex"), default="claude")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-config", action="store_true")
    mode.add_argument("--defer-passes", action="store_true", help="check publishers while agent connections await reset")
    mode.add_argument("--daily-intake", action="store_true", help="list verified releases for the weekly sitting without dispatch")
    mode.add_argument("--hold-release", nargs=5, metavar=("TOOL", "REPOSITORY", "TAG", "COMMIT", "CLEAR_UTC"),
                      help="record a hold's recheck time, for evidence outside the company's reach")
    mode.add_argument("--finish-release", nargs=4, metavar=("TOOL", "REPOSITORY", "TAG", "COMMIT"),
                      help="record a manager's final release disposition")
    mode.add_argument("--verify-release", nargs=2, metavar=("REPOSITORY", "TAG"),
                      help="check one published release the way the watcher does (signed notice and its proof runs) and say why not")
    mode.add_argument("--release-ready", nargs=4, help=argparse.SUPPRESS)
    args = parser.parse_args()
    company = args.company.resolve()
    try:
        passes = company / "passes"
        dispositions = Dispositions(passes)
        if args.release_ready:
            tool, repository, tag, sha = args.release_ready
            dispositions.reviewed(tool, repository, tag, sha)
            disposition = dispositions.matching(dispositions.read(), tool, repository, tag, sha)
            # Another manager pass may have settled or extended the hold before the runner got its lock.
            return 0 if disposition is None or due(disposition, sha, datetime.now(timezone.utc)) else DECIDED
        desktop = os.environ.get("RER_DESKTOP_AGENT") == "1"
        if args.verify_release:
            if desktop:
                release_desktop.handover(company)
            os.umask(0o077)
            passes.mkdir(exist_ok=True)
            return verify_release(company, *args.verify_release)
        decision = args.hold_release or args.finish_release
        if desktop and (args.daily_intake or decision):
            targets = release_desktop.targets(company)
            if args.daily_intake and not targets:
                return 0
        else:
            targets = targets_at(company)
        if args.check_config:
            return 0
        os.umask(0o077)
        passes.mkdir(exist_ok=True)
        if decision:
            tool, repository, tag, sha = decision[:4]
            retry_at = args.hold_release[4] if args.hold_release else None
            # The manager may have already reported the new running version before finishing it.
            check_release_target(company, targets, tool, repository, tag, sha, dispositions,
                                 installed=desktop and args.finish_release is not None)
            dispositions.record(tool, repository, tag, sha, retry_at, datetime.now(timezone.utc))
            return 0
        if args.daily_intake:
            output = sys.stdout
            with redirect_stdout(sys.stderr):
                return poll(company, args.agent, targets, passes / "release-watch.json", daily_output=output)
        with (passes / ".release-watch.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return 0
            return poll(company, args.agent, targets, passes / "release-watch.json", args.defer_passes)
    except release_desktop.Stopped:
        log("Business management stopped", file=sys.stderr)
        return 79
    except (OSError, ValueError) as error:
        log(f"check failed ({error})", file=sys.stderr if args.daily_intake else None)
        return 1


if __name__ == "__main__":
    sys.exit(main())
