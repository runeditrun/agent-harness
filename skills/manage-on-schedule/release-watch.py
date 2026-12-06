#!/usr/bin/env python3
"""Wake the company manager for verified releases and recorded holds that are due."""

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
import happytohelp_take
import release_notice
from release_github import Held, ProofRuns, RateLimited
from release_state import COMMIT, TAG, Dispositions, due, manager_pass, save_state
import serving


REPOSITORY = re.compile(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+")
WORKFLOW = re.compile(r"[A-Za-z0-9_-]+\.ya?ml")
FIELDS = {
    "tool": re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*"),
    "repository": REPOSITORY,
    "workflow": WORKFLOW,
    "event": re.compile(r"[a-z_]+"),
    "after": TAG,
}
BUSY = 75
EXHAUSTED = 76
DECIDED = 77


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
        # Older company configurations also carry workflow/event selectors.
        # Only the authenticated publisher notice selects proof.
        if not isinstance(target, dict) or set(target) not in ({"tool", "repository", "after"}, set(FIELDS)):
            raise ValueError(f"invalid fields in release target {index}")
        for field in target:
            pattern = FIELDS[field]
            value = target[field]
            if not isinstance(value, str) or not pattern.fullmatch(value):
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


def remote_tags(repository, pattern):
    tags, peeled = remote_refs(repository, pattern)
    return {tag: peeled.get(tag, sha) for tag, sha in tags.items()}


def stable_tags(target):
    tags = remote_tags(target["repository"], ("v*",))
    if not tags:
        raise ValueError("publisher has no stable vMAJOR.MINOR.PATCH tags")
    return sorted(tags.items(), key=lambda item: version(item[0]), reverse=True)


def verified_release(company, target, tag, sha, runs):
    tool, repository = target["tool"], target["repository"]
    try:
        tag_object, proofs = release_notice.required_runs(company, repository, tag, sha)
        for proof in proofs:
            run_id = proof["runId"]
            run = runs.at(repository, run_id)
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


def green_release(company, target, tags, last, dispositions, runs):
    tool, repository = target["tool"], target["repository"]
    now = datetime.now(timezone.utc)
    # A later delivery advances the checkpoint independently of any outstanding holds.
    for tag, sha in tags:
        if version(tag) <= version(target["after"]):
            break
        disposition = dispositions.get(Dispositions.key(tool, repository, tag))
        if disposition is None:
            continue
        if disposition["commit"] != sha:
            log(f"{tool} {tag} held, publisher moved a tag with a recorded disposition")
        elif due(disposition, sha, now):
            release = verified_release(company, target, tag, sha, runs)
            if release is not None:
                return release

    for tag, sha in tags:
        if version(tag) <= version(target["after"]):
            break
        if last.get("repository") == repository and version(tag) <= version(last["tag"]):
            if tag == last["tag"] and sha != last["commit"]:
                log(f"{tool} {tag} held, publisher moved a tag already delivered")
            break
        if Dispositions.key(tool, repository, tag) in dispositions:
            continue
        release = verified_release(company, target, tag, sha, runs)
        if release is not None:
            return release
    return None


def poll(company, agent, targets, state, defer_passes=False):
    waiting = False
    delivered = json.loads(state.read_text()) if state.exists() else {}
    dispositions = Dispositions(state.parent)
    runs = ProofRuns(state.with_name(".release-proof-runs.json"))
    runner = company / "pack/skills/manage-on-schedule/run-pass.sh"
    failed = False
    with ThreadPoolExecutor(max_workers=4) as pool:
        candidates = [(target, pool.submit(stable_tags, target)) for target in targets]
        for target, candidate in candidates:
            tool, repository = target["tool"], target["repository"]
            try:
                last = delivered.get(tool, {})
                release = green_release(company, target, candidate.result(), last, dispositions.read(), runs)
                if release is None:
                    continue
                tag, sha, run_url, run_ids = release
                if defer_passes:
                    waiting = True
                    continue
                if spool_watch(target):
                    save_state(state.with_name("spool-verified-release.json"), {
                        "repository": repository, "tag": tag, "commit": sha, "run_url": run_url,
                    })
                result = subprocess.run([
                    "/bin/bash", str(runner), str(company), agent, "--user",
                    "--release", tool, repository, tag, sha, run_url,
                ]).returncode
                if result == EXHAUSTED:
                    defer_passes = waiting = True
                    continue
                if result == BUSY:
                    log(f"{tool} {tag} waiting for the running manager pass")
                    break
                if result == DECIDED:
                    log(f"{tool} {tag} disposition changed before dispatch")
                    continue
                if result != 0:
                    raise ValueError(f"manager pass exited {result}")
                if last.get("repository") != repository or version(tag) > version(last["tag"]):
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
    return EXHAUSTED if waiting else int(failed)


def release_target(targets, tool, tag, sha):
    target = next((target for target in targets if target["tool"] == tool), None)
    if target is None or not TAG.fullmatch(tag) or not COMMIT.fullmatch(sha):
        raise ValueError("give a watched tool, stable tag and exact commit")
    if version(tag) <= version(target["after"]):
        raise ValueError("release must be newer than the watch baseline")
    return target


def spool_watch(target):
    return (target["tool"] == "spool" and target["repository"] == "just-every/run-spool"
            and target.get("workflow", "verify.yml") == "verify.yml" and target.get("event", "push") == "push")


def finish_spool(company, target, tag, sha, dispositions):
    manager = os.environ.get("MANAGER_RUNNER_PID")
    lock = company / "passes/.lock"
    notice = json.loads((lock / "spool-release.json").read_text())
    verified = json.loads((lock.parent / "spool-verified-release.json").read_text())
    if (not manager or (lock / "spool-manager").read_text() != manager
            or not spool_watch(target) or notice != verified
            or (notice["repository"], notice["tag"], notice["commit"]) != (target["repository"], tag, sha)):
        raise ValueError("Spool take requires its verified ordinary release pass")
    dispositions.record("spool", target["repository"], tag, sha, None, datetime.now(timezone.utc), taken=True)


def finish_take(company, target, tag, sha, dispositions):
    """Any other watched tool: a take is recorded only inside the manager's own pass, for a tag the
    publisher still names, once the company's deployment is read back serving that release."""
    tool = target["tool"]
    manager_pass(company)
    refs = f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}"
    if remote_tags(target["repository"], refs).get(tag) != sha:
        raise ValueError("the publisher tag does not name this commit")
    try:
        entry = json.loads((company / "pass-policy.json").read_bytes())["tools"][tool]
    except (OSError, ValueError, KeyError, TypeError):
        entry = None
    seen = serving.observe(serving.record_path(company, tool, entry, None), os.environ.get("RER_STARTER_NODE") or "node")
    serving.require(seen, tag[1:], sha)
    dispositions.record(tool, target["repository"], tag, sha, None, datetime.now(timezone.utc),
                        taken=True, serving=serving.deployment(seen))
    log(f"{tool} {tag} {sha} take recorded, serving {seen['versionId']}; "
        "the runner registers its publisher packet at the end of this pass")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("company", type=Path)
    parser.add_argument("agent", nargs="?", choices=("claude", "codex"), default="claude")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-config", action="store_true")
    mode.add_argument("--defer-passes", action="store_true", help="check publishers while agent connections await reset")
    mode.add_argument("--hold-release", nargs=4, metavar=("TOOL", "TAG", "COMMIT", "CLEAR_UTC"),
                      help="record a manager hold until a future UTC time")
    mode.add_argument("--finish-release", nargs=3, metavar=("TOOL", "TAG", "COMMIT"),
                      help="record a manager's final release disposition")
    mode.add_argument("--release-ready", nargs=4, help=argparse.SUPPRESS)
    finish = parser.add_mutually_exclusive_group()
    finish.add_argument("--taken", action="store_true", help="record the take of the release the company's deployment now serves")
    finish.add_argument("--reconcile-taken", action="store_true", help="recheck an unclassified legacy final against current serving evidence")
    args = parser.parse_args()
    if (args.taken or args.reconcile_taken) and not args.finish_release:
        parser.error("a serving verification requires --finish-release")
    company = args.company.resolve()
    try:
        passes = company / "passes"
        dispositions = Dispositions(passes)
        if args.release_ready:
            tool, repository, tag, sha = args.release_ready
            disposition = dispositions.read().get(Dispositions.key(tool, repository, tag))
            # Another manager pass may have settled or extended the hold before the runner got its lock.
            return 0 if disposition is None or due(disposition, sha, datetime.now(timezone.utc)) else DECIDED
        targets = targets_at(company)
        if args.check_config:
            return 0
        os.umask(0o077)
        passes.mkdir(exist_ok=True)
        decision = args.hold_release or args.finish_release
        if decision:
            tool, tag, sha = decision[:3]
            retry_at = args.hold_release[3] if args.hold_release else None
            target = release_target(targets, tool, tag, sha)
            subject = (tool, target["repository"].lower(), tag)
            if args.taken and tool != "happytohelp":
                # The runner registers each serving take's publisher packet itself at the end of the pass.
                try:
                    (finish_spool if tool == "spool" else finish_take)(company, target, tag, sha, dispositions)
                except ValueError as error:
                    log(f"{tool} {tag} take held: {error}")
                    return 1
            elif args.taken or args.reconcile_taken:
                happytohelp_take.request(company, subject, sha, args.reconcile_taken)
            else:
                dispositions.record(*subject, sha, retry_at, datetime.now(timezone.utc),
                                    refused=happytohelp_take.selected(subject) and retry_at is None)
            return 0
        with (passes / ".release-watch.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return 0
            return poll(company, args.agent, targets, passes / "release-watch.json", args.defer_passes)
    except (OSError, ValueError) as error:
        log(f"check failed ({error})")
        return 1


if __name__ == "__main__":
    sys.exit(main())
