"""Credential-free public GitHub reads used by the paired release watcher."""

from datetime import datetime, timedelta, timezone
import json
import os
import socket
import struct
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from release_state import save_state


class RateLimited(Exception):
    pass


class Held(ValueError):
    """A release is not ready for delivery."""


class NotFound(Held):
    """GitHub answered 404 for this URL."""


class PublicRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Only a public release asset is expected to redirect, to GitHub's asset CDN.
        if (urlsplit(req.full_url).netloc == "github.com"
                and urlsplit(newurl)[:2] == ("https", "release-assets.githubusercontent.com")):
            return super().redirect_request(req, fp, code, msg, headers, newurl)
        return None


PUBLIC_HTTP = build_opener(ProxyHandler({}), PublicRedirect())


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


def read(url, limit, previous=None):
    headers = {"Accept": "application/vnd.github+json"} if urlsplit(url).netloc == "api.github.com" else {}
    if urlsplit(url).netloc == "runeditrun.com":
        headers["User-Agent"] = "RunEditRun-Release-Verifier/1.0"
    if previous is not None:
        headers["If-None-Match"] = previous["etag"]
    try:
        with PUBLIC_HTTP.open(Request(url, headers=headers), timeout=15) as response:
            data = response.read(limit + 1)
            if len(data) > limit:
                raise Held("publisher response exceeds the read limit")
            return data, response.headers.get("ETag")
    except HTTPError as error:
        with error:
            if error.code == 304 and previous is not None:
                return None, previous["etag"]
            if error.code == 404:
                raise NotFound("publisher release, asset or run is missing") from None
            reset = rate_limit_reset(error)
            if reset is not None:
                raise RateLimited(reset) from None
            raise


class Metadata:
    """Use the setup host's public reader when the launcher has selected it."""

    def __init__(self, company):
        try:
            self.socket_path = (company / "launch" / "release-metadata-socket").read_text().strip()
        except FileNotFoundError:
            self.socket_path = None

    def read(self, path, previous=None):
        limit = 1024 * 1024
        if self.socket_path is None:
            return read("https://api.github.com" + path, limit, previous)
        try:
            with socket.socket(socket.AF_UNIX) as connection:
                connection.settimeout(15)
                connection.connect(self.socket_path)
                if peer_uid(connection) != os.getuid():
                    raise OSError("unexpected reader identity")
                connection.sendall(path.encode("ascii") + b"\n")
                with connection.makefile("rb") as stream:
                    data = stream.readline(limit + 1)
            if not data.endswith(b"\n") or len(data) > limit:
                raise ValueError("incomplete reply")
            answer = json.loads(data)
            status = answer["status"]
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise OSError("host release metadata reader unavailable") from error
        if status == 404:
            raise NotFound("publisher release or run is missing")
        if status == 429:
            raise RateLimited(answer.get("reset", "unknown"))
        if status != 200 or not isinstance(answer.get("value"), dict):
            raise OSError("host release metadata reader could not check GitHub")
        return json.dumps(answer["value"]).encode(), None


def peer_uid(connection):
    if hasattr(socket, "LOCAL_PEERCRED"):
        # macOS SOL_LOCAL is 0, and xucred begins with its version and effective UID.
        return struct.unpack("=II", connection.getsockopt(0, socket.LOCAL_PEERCRED, 8))[1]
    return struct.unpack("=iII", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]


class ProofRuns:
    def __init__(self, path, metadata):
        self.path = path
        self.metadata = metadata
        self.previous = json.loads(path.read_bytes()) if path.exists() else {}
        self.cached = self.previous.copy()

    def at(self, repository, run_id):
        """The run, or None when GitHub no longer keeps it (404)."""
        key = f"{repository.lower()}/{run_id}"
        previous = self.cached.get(key)
        try:
            data, etag = self.metadata.read(f"/repos/{repository}/actions/runs/{run_id}", previous)
        except NotFound:
            # GitHub deletes a run after its retention window. Only this definite 404 says so; any other error propagates.
            self.cached.pop(key, None)
            return None
        if data is None:
            return previous["run"]
        run = json.loads(data)
        if etag:
            self.cached[key] = {"etag": etag, "run": run}
        else:
            self.cached.pop(key, None)
        return run

    def forget(self, repository, run_ids):
        for run_id in run_ids:
            self.cached.pop(f"{repository.lower()}/{run_id}", None)

    def save(self):
        if self.cached != self.previous:
            save_state(self.path, self.cached)
