"""Release-wide holds: the public feed's releaseHolds[] plus the company's own known holds.

A hold names a published tag at its peeled revision. It holds that tag and every newer tag of its repository until a
hold row names a replacement {tag, revision}; only that exact tag at that exact revision, or a later tag, is clear of it.
A newer tag alone, or a row missing from a read, never lifts a known hold: rows once served are kept in the company's
state, and the company's own `release-holds.json` stays in force beside the feed.
"""

from datetime import datetime, timezone
import json
import os
import re
from urllib.error import HTTPError
from urllib.request import Request


FEED = "https://runeditrun.com/data/seeds.json"
TAG = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
COMMIT = re.compile(r"[0-9a-f]{40}")
REPOSITORY = re.compile(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+")
LIMIT = 16 * 1024 * 1024


def version(tag):
    return tuple(map(int, TAG.fullmatch(tag).groups()))


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def key(repository, tag):
    return f"{repository.lower()}@{tag}"


def row(raw):
    """Return (hold, problem). A hold with a bad replacement is kept without one."""
    if not isinstance(raw, dict):
        return None, "a row is not an object"
    repository, tag, revision = raw.get("repository"), raw.get("tag"), raw.get("revision")
    if not all(isinstance(value, str) for value in (repository, tag, revision)) or not (
        REPOSITORY.fullmatch(repository) and TAG.fullmatch(tag) and COMMIT.fullmatch(revision)
    ):
        return None, f"row {raw.get('id')!r} lacks a valid repository, tag or revision"
    hold = {
        "id": raw.get("id") if isinstance(raw.get("id"), str) else tag,
        "repository": repository, "tag": tag, "revision": revision,
        "reason": raw.get("reason") if isinstance(raw.get("reason"), str) else None,
        "replacement": None,
    }
    replacement = raw.get("replacement")
    if replacement is None:
        return hold, None
    if (
        isinstance(replacement, dict)
        and isinstance(replacement.get("tag"), str) and TAG.fullmatch(replacement["tag"])
        and isinstance(replacement.get("revision"), str) and COMMIT.fullmatch(replacement["revision"])
        and version(replacement["tag"]) > version(tag)
    ):
        hold["replacement"] = {"tag": replacement["tag"], "revision": replacement["revision"]}
        return hold, None
    return hold, f"hold {hold['id']} names an unusable replacement; kept without one"


def company_holds(company):
    """The company's own known holds; a malformed file stops the tick rather than lifting anything."""
    path = company / "release-holds.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    rows = data.get("holds") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise ValueError(f"{path} must hold a holds array")
    holds = {}
    for raw in rows:
        hold, problem = row(raw)
        if problem:
            raise ValueError(f"{path}: {problem}")
        holds[key(hold["repository"], hold["tag"])] = hold
    return holds


def read_feed(opener, previous_etag=None):
    """Return (rows or None for unchanged, etag, problems). Raises when the feed cannot be read at all."""
    url = os.environ.get("RELEASE_HOLDS_URL") or FEED
    headers = {"Accept": "application/json", "User-Agent": "rer-agent-harness-release-watch"}
    if previous_etag:
        headers["If-None-Match"] = previous_etag
    try:
        with opener.open(Request(url, headers=headers), timeout=15) as response:
            body = response.read(LIMIT + 1)
            etag = response.headers.get("ETag")
    except HTTPError as error:
        with error:
            if error.code == 304 and previous_etag:
                return None, previous_etag, []
            raise
    if len(body) > LIMIT:
        raise ValueError("release holds feed is larger than the watcher reads")
    data = json.loads(body)
    raw_rows = data.get("releaseHolds") if isinstance(data, dict) else None
    if not isinstance(raw_rows, list):
        raise ValueError("release holds feed has no releaseHolds array")
    rows, problems = {}, []
    for raw in raw_rows:
        hold, problem = row(raw)
        if problem:
            problems.append(problem)
        if hold:
            rows[key(hold["repository"], hold["tag"])] = hold
    return rows, etag, problems


class Holds:
    """Known holds for one tick: company record, rows served now, and rows served before."""

    def __init__(self, company, state_path, opener):
        self.state_path = state_path
        self.previous = json.loads(state_path.read_text()) if state_path.exists() else {}
        self.state = json.loads(json.dumps(self.previous))
        self.state.setdefault("served", {})
        company_rows = company_holds(company)
        self.served_now, self.notes = set(), []
        try:
            rows, etag, problems = read_feed(opener, self.state.get("etag"))
        except (OSError, ValueError) as error:
            self.feed = f"unavailable ({error})"
            self.notes.append(f"release holds feed unavailable ({error}); keeping known holds")
        else:
            if rows is None:
                rows = {name: hold for name, hold in self.state["served"].items() if hold.get("lastServed") == self.state.get("read")}
            read = now()
            for name, hold in rows.items():
                self.state["served"][name] = {**hold, "lastServed": read}
            self.state.update(read=read, etag=etag if not problems else None)
            self.served_now = set(rows)
            self.feed = f"served {len(rows)} rows" + (f", {len(problems)} unusable" if problems else "")
            self.notes.extend(problems)
        self.holds = {}
        for name, hold in self.state["served"].items():
            self.holds[name] = {**hold, "source": "served" if name in self.served_now else f"last served {hold.get('lastServed')}"}
        for name, hold in company_rows.items():
            served = self.holds.get(name)
            replacement = served["replacement"] if served and served.get("replacement") else hold["replacement"]
            source = "company record" if not served else served["source"] + " and company record"
            self.holds[name] = {**hold, "replacement": replacement, "source": source}
        unserved = [hold for name, hold in self.holds.items() if name not in self.served_now]
        if unserved:
            self.notes.append(
                f"{len(unserved)} known holds not in this feed read, kept: "
                + ", ".join(f"{hold['repository']} {hold['tag']}" for hold in unserved)
            )
        self.summary = f"release holds: feed {self.feed}; {len(self.holds)} known holds in force"

    def blocking(self, repository, tag, sha):
        """Return the words of each hold on this release, or an empty list when none applies."""
        found = []
        for hold in self.holds.values():
            if hold["repository"].lower() != repository.lower() or version(tag) < version(hold["tag"]):
                continue
            replacement = hold["replacement"]
            where = f"hold {hold['id']} on {hold['tag']} {hold['revision'][:12]} ({hold['source']})"
            if replacement is None:
                found.append(f"{where}: no qualified replacement named")
            elif version(tag) < version(replacement["tag"]):
                found.append(f"{where}: older than named replacement {replacement['tag']}")
            elif tag == replacement["tag"] and sha != replacement["revision"]:
                found.append(f"{where}: replacement {tag} names {replacement['revision'][:12]}, publisher serves {sha[:12]}")
        return found

    def news(self):
        """Lines worth logging: the summary and its notes when they differ from the last tick's."""
        lines = [self.summary, *self.notes]
        return lines if lines != self.previous.get("logged") else []

    def save(self, save_state):
        self.state["logged"] = [self.summary, *self.notes]
        save_state(self.state_path, self.state)
