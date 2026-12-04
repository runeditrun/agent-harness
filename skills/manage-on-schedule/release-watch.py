#!/usr/bin/env python3
"""Wake the company manager when a configured public publisher verifies a newer tag that no release hold covers."""

import argparse
import importlib.util
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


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
BUSY = 75
_holds_spec = importlib.util.spec_from_file_location("release_holds", Path(__file__).with_name("release_holds.py"))
release_holds = importlib.util.module_from_spec(_holds_spec)
_holds_spec.loader.exec_module(release_holds)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


PUBLIC_HTTP = build_opener(ProxyHandler({}), NoRedirect())


class RateLimited(Exception):
    pass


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


def rate_limit_reset(error):
    remaining = error.headers.get("X-RateLimit-Remaining")
    retry_after = error.headers.get("Retry-After")
    if error.code != 429 and (
        error.code != 403
        or (remaining != "0" and retry_after is None and b"rate limit" not in error.read(4096).lower())
    ):
        return None

    now = datetime.now(timezone.utc)
    deadlines = []
    if retry_after is not None:
        try:
            deadlines.append(now + timedelta(seconds=int(retry_after)))
        except (ValueError, OverflowError):
            pass
    if remaining == "0":
        try:
            deadlines.append(datetime.fromtimestamp(int(error.headers.get("X-RateLimit-Reset", "")), timezone.utc))
        except (ValueError, OverflowError, OSError):
            pass
    return max(deadlines, default=now + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")


def workflow_runs(repository, sha, previous):
    query = urlencode({"head_sha": sha, "per_page": 100})
    endpoint = f"https://api.github.com/repos/{repository}/actions/runs?{query}"
    headers = {"Accept": "application/vnd.github+json"}
    if previous is not None:
        headers["If-None-Match"] = previous["etag"]
    request = Request(endpoint, headers=headers)
    try:
        with PUBLIC_HTTP.open(request, timeout=15) as response:
            result = json.load(response)
            etag = response.headers.get("ETag")
            next_page = 'rel="next"' in response.headers.get("Link", "")
    except HTTPError as error:
        with error:
            if error.code == 304:
                if previous is None:
                    raise ValueError("publisher returned 304 without a cached run listing") from error
                return previous
            reset = rate_limit_reset(error)
            if reset is not None:
                raise RateLimited(reset) from error
            raise

    runs = result["workflow_runs"]
    total = result["total_count"]
    if not isinstance(runs, list) or type(total) is not int or total < 0:
        raise ValueError("publisher run listing could not be verified")
    if next_page or len(runs) != total or len({run["id"] for run in runs}) != total:
        raise ValueError("publisher run listing was incomplete")
    return {"etag": etag, "runs": runs}


class RunListings:
    def __init__(self, path):
        self.path = path
        self.previous = json.loads(path.read_text()) if path.exists() else {}
        self.cached = self.previous.copy()
        self.checked = {}

    def at(self, repository, sha):
        key = f"{repository.lower()}@{sha}"
        if key not in self.checked:
            try:
                listing = workflow_runs(repository, sha, self.cached.get(key))
            except (OSError, KeyError, TypeError, ValueError) as error:
                self.checked[key] = error
            else:
                self.checked[key] = listing["runs"]
                if listing["etag"]:
                    self.cached[key] = listing
                else:
                    self.cached.pop(key, None)
        runs = self.checked[key]
        if isinstance(runs, Exception):
            raise runs
        return runs

    def forget(self, repository, sha):
        self.cached.pop(f"{repository.lower()}@{sha}", None)

    def save(self):
        if self.cached != self.previous:
            save_state(self.path, self.cached)


def verdict(target, tag, sha, runs):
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


def save_state(path, state):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as output:
        scratch = Path(output.name)
        try:
            json.dump(state, output)
            output.flush()
            os.replace(scratch, path)
        finally:
            scratch.unlink(missing_ok=True)


def new_green_release(target, tags, last, listings, holds):
    tool, repository = target["tool"], target["repository"]
    for tag, sha in tags:
        if version(tag) <= version(target["after"]):
            break
        if last.get("repository") == repository and version(tag) <= version(last["tag"]):
            if tag == last["tag"] and sha != last["commit"]:
                log(f"{tool} {tag} held, publisher moved a tag already delivered")
            break
        held = holds.blocking(repository, tag, sha)
        if held:
            log(f"{tool} {tag} {sha} release hold, not delivered: {'; '.join(held)}")
            continue
        message, run_url = verdict(target, tag, sha, listings.at(repository, sha))
        log(f"{tool} {tag} {sha} {message}")
        if run_url is None:
            continue
        tag_refs = f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}"
        if remote_tags(repository, tag_refs).get(tag) != sha:
            log(f"{tool} {tag} held, publisher moved or removed the tag during verification")
            continue
        return tag, sha, run_url
    return None


def assess_holds(holds, targets):
    """Say, per known hold, which published tags it holds and whether this company runs that tool."""
    watched = {target["repository"].lower(): target for target in targets}
    for hold in holds.holds.values():
        replacement = hold["replacement"]
        target = watched.get(hold["repository"].lower())
        if target is None:
            scope = "not watched by this company: no installed-tool or rollout decision here"
        elif version(target["after"]) >= version(hold["tag"]):
            scope = f"installed {target['tool']} {target['after']} is at or past the held tag: keeping or rolling back is the manager's rollout decision"
        else:
            scope = f"installed {target['tool']} {target['after']} predates the hold and is not held by it"
        log(f"hold {hold['id']} {hold['repository']} {hold['tag']} {hold['revision']} ({hold['source']}); "
            f"replacement {replacement['tag'] + ' ' + replacement['revision'] if replacement else 'none'}; {scope}")
        try:
            tags = remote_tags(hold["repository"], ("v*",))
        except (OSError, subprocess.SubprocessError) as error:
            log(f"hold {hold['id']} published tags unreadable ({error}); hold kept")
            continue
        for tag, sha in sorted(tags.items(), key=lambda item: version(item[0]), reverse=True):
            if version(tag) < version(hold["tag"]):
                break
            held = holds.blocking(hold["repository"], tag, sha)
            log(f"  {hold['repository']} {tag} {sha} " + ("held: " + "; ".join(held) if held else "clear of release holds"))


def poll(company, agent, targets, state, assess=False):
    delivered = json.loads(state.read_text()) if state.exists() else {}
    listings = RunListings(state.with_name(".release-watch-runs.json"))
    holds = release_holds.Holds(company, state.with_name("release-holds.json"), PUBLIC_HTTP)
    for line in ([holds.summary, *holds.notes] if assess else holds.news()):
        log(line)
    runner = company / "pack/skills/manage-on-schedule/run-pass.sh"
    failed = False
    with ThreadPoolExecutor(max_workers=4) as pool:
        candidates = [(target, pool.submit(stable_tags, target)) for target in targets]
        for target, candidate in candidates:
            tool, repository = target["tool"], target["repository"]
            try:
                release = new_green_release(target, candidate.result(), delivered.get(tool, {}), listings, holds)
                if release is None:
                    continue
                tag, sha, run_url = release
                if assess:
                    log(f"{tool} {tag} {sha} would wake the manager ({run_url}); the rollout decision is the manager's")
                    continue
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
                listings.forget(repository, sha)
                log(f"{tool} {tag} delivered to the manager ({run_url})")
            except RateLimited as error:
                log(f"{tool} waiting for GitHub rate limit reset at {error}")
                break
            except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError) as error:
                failed = True
                log(f"{tool} check failed ({error})")
    if assess:
        assess_holds(holds, targets)
        return int(failed)
    listings.save()
    holds.save(save_state)
    return int(failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("company", type=Path)
    parser.add_argument("agent", nargs="?", choices=("claude", "codex"), default="claude")
    parser.add_argument("--check-config", action="store_true")
    parser.add_argument("--assess", action="store_true",
                        help="print each release decision and known hold; wake nothing and write nothing")
    args = parser.parse_args()
    company = args.company.resolve()
    try:
        targets = targets_at(company)
        if args.check_config:
            return 0
        if args.assess:
            return poll(company, args.agent, targets, company / "passes/release-watch.json", assess=True)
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
