"""The Business's daily-account door, called through the company's paired rer: account.read and account.post.

Each call answers (ok, answer, code, path): the door's JSON answer on success, otherwise a short refusal code and the
refused argument path. Nothing here reads or logs an item's words.
"""

import json
import os
import re
import subprocess


def call(company, folder, tool, args):
    request = folder / f".{tool}-{os.getpid()}.json"
    fd = os.open(request, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(args, handle)
    try:
        done = subprocess.run([os.environ.get("RER_BIN", "rer"), "business", "call", tool, "--args", f"@{request}", "--json"],
                              cwd=company, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return False, {}, "rer_unavailable", ""
    finally:
        request.unlink(missing_ok=True)
    try:
        answer = json.loads(done.stdout.strip().splitlines()[-1]) if done.stdout.strip() else {}
    except ValueError:
        answer = {}
    if not isinstance(answer, dict):
        answer = {}
    if done.returncode == 0:
        return True, answer, "ok", ""
    code = answer.get("code") or answer.get("error")
    if code:
        return False, answer, re.sub(r"[^a-z0-9_.-]", "", str(code).lower())[:60], str(answer.get("path", ""))[:40]
    # A door the Business does not serve yet is an MCP parameter error with no code: keep rer's own first line, cut short.
    said = re.sub(r"[^A-Za-z0-9 :._-]", "", (done.stderr.strip().splitlines() or [""])[0])[:80].strip()
    return False, answer, f"exit_{done.returncode}" + (f": {said}" if said else ""), ""


def held_keys(company, folder, day):
    """The keys the Business already holds for `day`, or None and the refusal code."""
    ok, answer, code, _ = call(company, folder, "account.read", {"date": day})
    items = answer.get("items") if ok else None
    if not isinstance(items, list) or not all(isinstance(row, dict) and isinstance(row.get("key"), str) for row in items):
        return None, code if not ok else "account_read_unreadable"
    return {row["key"] for row in items}, "ok"


def post(company, folder, day, pass_id, entries):
    args = {"date": day, "pass": pass_id,
            "items": [{k: e[k] for k in ("key", "kind", "words", "evidence") if k in e} for e in entries]}
    ok, _, code, path = call(company, folder, "account.post", args)
    return ok, code, path
