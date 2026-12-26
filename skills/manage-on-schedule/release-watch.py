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
from release_state import COMMIT, REPOSITORY, TAG, TOOL, Dispositions, due, version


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


def green_releases(company, target, tags, bound, reopened, dispositions, runs, daily=False):
    tool, repository = target["tool"], target["repository"]
    now = datetime.now(timezone.utc)
    reviewed, conflicts = {}, set()
    for key, sha in bound.items():
        name, publisher, tag = key.split(":")
        if name != tool:
            continue
        watched_key = Dispositions.key(tool, repository, tag)
        decision = dispositions.get(watched_key)
        if publisher != repository:
            # A legitimate independent review can produce the same two rows.
            if watched_key not in bound and decision == {"commit": sha, "retry_at": None}:
                log(f"{tool} {tag} {sha} delivered at {publisher}, final at {repository}, "
                    "check the original review if older writers were used")
            continue
        reviewed[tag] = sha
        if decision and decision["commit"] != sha:
            conflicts.add(tag)
            log(f"{tool} {repository} {tag} delivery {sha} conflicts with disposition "
                f"{decision['commit']} {decision['retry_at'] or 'final'}, review with --reopen-release")

    for key, sha in reopened.items():
        name, publisher, tag = key.split(":")
        if name != tool or publisher != repository:
            continue
        if reviewed.setdefault(tag, sha) != sha:
            conflicts.add(tag)
            log(f"{tool} {repository} {tag} reopened commit {sha} conflicts with delivery {reviewed[tag]}")

    baseline = version(target["after"])
    latest = max(baseline, Dispositions.latest_final(dispositions, tool, repository), *map(version, reviewed))

    # Tags are newest first. Offer one green update and keep outstanding
    # reviews visible. A due hold gets its turn after any newer update.
    for tag, sha in tags:
        current = version(tag)
        if not daily and current <= baseline:
            break
        if tag in conflicts:
            continue
        disposition = dispositions.get(Dispositions.key(tool, repository, tag))
        if tag in reviewed and reviewed[tag] != sha:
            log(f"{tool} {tag} held, publisher moved a tag already reviewed")
            continue
        if disposition and disposition["commit"] != sha:
            log(f"{tool} {tag} held, publisher moved a tag with a recorded disposition")
            continue
        if disposition is not None:
            if not due(disposition, sha, now):
                continue
        elif tag in reviewed:
            if not daily or current <= baseline:
                continue
        elif current <= latest:
            continue
        release = verified_release(company, target, tag, sha, runs)
        if release is not None:
            review_only = current < latest or current <= baseline or (tag in reviewed and disposition is None)
            yield release, review_only
            latest = max(latest, current)


def poll(company, agent, targets, state, defer_passes=False, daily_output=None):
    waiting = False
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
                with dispositions.locked() as decisions:
                    bound = dispositions.bindings()
                    reopened = dispositions.open_reviews(decisions)
                releases = green_releases(company, target, candidate.result(), bound, reopened, decisions, runs, daily)
                if daily:
                    for (tag, sha, run_url, _), review_only in releases:
                        label = " review-only" if review_only else ""
                        print(f"{tool} {repository} {tag} {sha} {run_url}{label}", file=daily_output)
                    continue
                release = next(releases, None)
                if release is None:
                    continue
                (tag, sha, run_url, run_ids), _ = release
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


def watched(targets, tool, repository, tag, sha):
    target = next((target for target in targets if target["tool"] == tool), None)
    if target is None or not TAG.fullmatch(tag) or not COMMIT.fullmatch(sha):
        raise ValueError("give a watched tool, stable tag and exact commit")
    if not REPOSITORY.fullmatch(repository) or repository.lower() != target["repository"].lower():
        raise ValueError("reviewed repository must match the watched repository for this tool")
    return target


def check_baseline(target, tag, installed):
    if version(tag) <= version(target["after"]) and not (installed and tag == target["after"]):
        raise ValueError("release must be newer than the watch baseline")


def verify_review(company, desktop, release, installed=False):
    tool, repository, tag, sha = release
    if verify_release(company, repository, tag, expected_commit=sha) != 0:
        raise ValueError("could not verify the reviewed release")
    # Public verification may take time. Recheck the watch before writing.
    targets = release_desktop.targets(company) if desktop else targets_at(company)
    check_baseline(watched(targets, *release), tag, installed)


def reopen_review(company, desktop, targets, dispositions, args):
    request = args.reopen_release or args.reopen_misattributed
    release = request[:4]
    tool, repository, tag, sha = release
    check_baseline(watched(targets, *release), tag, installed=desktop)
    if args.reopen_release:
        original = repository
        prior, retry = request[4:]
        if not COMMIT.fullmatch(prior) or prior == sha:
            raise ValueError("give the different commit in the disputed disposition")
    else:
        original = request[4]
        if not REPOSITORY.fullmatch(original) or original.lower() == repository.lower():
            raise ValueError("give the original publisher of the delivered release")
        prior, retry = sha, "final"
    expected = {"commit": prior, "retry_at": None if retry == "final" else retry}
    with dispositions.idle_watcher():
        with dispositions.locked() as state:
            checked = dispositions.disputed(state, *release, original, expected)
        verify_review(company, desktop, release, installed=desktop)
        archive = dispositions.reopen(*release, original, expected, checked)
    log(f"dispute preserved in {archive.name}, review {tool} {repository} {tag} {sha} afresh")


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
    mode.add_argument("--review-state", action="store_true",
                      help="show local deliveries and decisions, including displaced reviews, without polling")
    mode.add_argument("--reopen-release", nargs=6,
                      metavar=("TOOL", "REPOSITORY", "TAG", "DELIVERED_COMMIT", "DECIDED_COMMIT", "FINAL_OR_UTC"),
                      help="archive a conflicting disposition and reopen the verified delivery for review")
    mode.add_argument("--reopen-misattributed", nargs=5,
                      metavar=("TOOL", "REPOSITORY", "TAG", "COMMIT", "ORIGINAL_REPOSITORY"),
                      help="reopen a confirmed legacy finish recorded against the wrong publisher")
    mode.add_argument("--verify-release", nargs=2, metavar=("REPOSITORY", "TAG"),
                      help="check one published release the way the watcher does (signed notice and its proof runs) and say why not")
    mode.add_argument("--release-ready", nargs=4, help=argparse.SUPPRESS)
    args = parser.parse_args()
    company = args.company.resolve()
    try:
        passes = company / "passes"
        dispositions = Dispositions(passes)
        os.umask(0o077)
        if args.review_state:
            passes.mkdir(exist_ok=True)
            with dispositions.locked() as decisions:
                report = {"delivery": dispositions.bindings(), "disposition": decisions}
                reopened = dispositions.open_reviews(decisions)
                if reopened:
                    report["reopened"] = reopened
                print(json.dumps(report, sort_keys=True))
            return 0
        if args.release_ready:
            tool, repository, tag, sha = args.release_ready
            passes.mkdir(exist_ok=True)
            with dispositions.locked() as state:
                dispositions.reviewed(tool, repository, tag, sha)
                disposition = dispositions.matching(state, tool, repository, tag, sha)
            # Another pass may have finished a newer version or extended a
            # hold before the runner got its lock. Due holds still get a turn.
            if disposition is not None:
                return 0 if due(disposition, sha, datetime.now(timezone.utc)) else DECIDED
            if not TAG.fullmatch(tag):
                raise ValueError("invalid release tag")
            return DECIDED if version(tag) < dispositions.latest_final(state, tool, repository) else 0
        desktop = os.environ.get("RER_DESKTOP_AGENT") == "1"
        if args.verify_release:
            if desktop:
                release_desktop.handover(company)
            passes.mkdir(exist_ok=True)
            return verify_release(company, *args.verify_release)
        decision = args.hold_release or args.finish_release
        reopen = args.reopen_release or args.reopen_misattributed
        if desktop and (args.daily_intake or decision or reopen):
            targets = release_desktop.targets(company)
            if args.daily_intake and not targets:
                return 0
        else:
            targets = targets_at(company)
        if args.check_config:
            return 0
        passes.mkdir(exist_ok=True)
        if reopen:
            reopen_review(company, desktop, targets, dispositions, args)
            return 0
        if decision:
            release = decision[:4]
            tool, repository, tag, sha = release
            retry_at = args.hold_release[4] if args.hold_release else None
            target = watched(targets, *release)
            verified = False
            if Dispositions.key(tool, repository, tag) not in dispositions.read():
                # The manager may have reported the new running version before finishing.
                installed = desktop and args.finish_release is not None
                check_baseline(target, tag, installed)
                if not dispositions.reviewed(*release):
                    verify_review(company, desktop, release, installed)
                    verified = True
            dispositions.record(*release, retry_at, datetime.now(timezone.utc), verified)
            return 0
        if args.daily_intake:
            output = sys.stdout
            with redirect_stdout(sys.stderr):
                return poll(company, args.agent, targets, passes / "release-watch.json", daily_output=output)
        with dispositions.watch_lock.open("a") as lock:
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
