"""The company's daily account: what its manager did, what came of it, what waits and the evidence, one dated account a day.

run-pass.sh runs this after each pass's agent ends, still holding its pass lock, without a model. A specialist pass runs
beside a manager pass, so the ledger is read and written under passes/account/.ledger.lock:

    python3 -I daily-account.py COMPANY PASS_ID CAUSE AGENT_EXIT

1. The runner's own line: the pass ran, what woke it and how it ended (observed here, never written by the agent).
2. The agent's lines from passes/<PASS_ID>.account.json, {"items": [{"kind", "words", "evidence"?}]}, each checked here.
3. Both merge into passes/account/<YYYY-MM-DD>.json (the pass's UTC day), keyed by kind and words: a repeated pass, a
   resumed pass or a restart that writes the same line adds nothing.
4. A paired desktop posts this pass's lines unless policy holds them. Elsewhere explicit admission drains pending days.
   The door upserts by key, so a resend after a crash is harmless. No line is ever mailed.

The log records counts and refusal codes, never the words.
"""

from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys


ACCOUNT_TOOL = "account.post"
KINDS = ("did", "outcome", "decision", "evidence")
WORDS_MAX = 200
EVIDENCE_MAX = 120
ITEMS_PER_PASS = 20
POST_DAY_MAX = 60  # The Business limits published keys, not the private ledger.
POST_BATCH = 40
# The Business accepts writes for this inclusive window around the current UTC day.
POST_DAYS_PAST = 2
POST_DAYS_AHEAD = 1
PASS_ID = re.compile(r"^(?:manager|specialist)-(\d{8})T(\d{6})Z$")
# Owner-facing words carry no link, address, phone number or anything shaped like a key; the Business checks again.
LINK = re.compile(r"(?i)\b(?:https?://|www\.)|\b[\w.-]+\.(?:com|net|org|io|dev|app)/\S")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"(?<![\w.,])\+?\d(?:[ ()-]?\d){8,}(?![\w,])")
TOKEN = re.compile(r"[A-Za-z0-9_+/=-]{24,}")
EVIDENCE_PART = re.compile(r"^(?:(?:manager|specialist)-\d{8}T\d{6}Z|[0-9a-f]{7,40}|[A-Za-z0-9_][A-Za-z0-9._/-]{0,100})$")
CAUSES = {"daily": "the daily check", "wake": "a change in the Business or a tool", "specialist": "a tool's event",
          "release": "a new release", "scheduled": "its schedule"}


class Refused(ValueError):
    """One agent line the account cannot carry, named by its reason only."""


def plain_words(value):
    if not isinstance(value, str):
        raise Refused("words")
    if re.search(r"[\x00-\x1f\x7f]", value.replace("\n", " ").replace("\t", " ")):
        raise Refused("words")
    words = re.sub(r"\s+", " ", value).strip()
    if not words or len(words) > WORDS_MAX:
        raise Refused("words_length")
    if LINK.search(words):
        raise Refused("words_link")
    if EMAIL.search(words) or PHONE.search(words):
        raise Refused("words_contact")
    if any(re.search(r"[A-Za-z]", t) and re.search(r"\d", t) for t in TOKEN.findall(words)):
        raise Refused("words_secret")
    return words


def evidence_ref(value):
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > EVIDENCE_MAX:
        raise Refused("evidence")
    parts = [part.strip() for part in value.split(",")]
    if not all(EVIDENCE_PART.match(part) and ".." not in part for part in parts):
        raise Refused("evidence")
    return ", ".join(parts)


def item(kind, words, evidence, pass_id, at, own=""):
    """An account line keyed by its kind and words; `own` (the runner's line: its pass id) keeps it apart from other passes'."""
    if kind not in KINDS:
        raise Refused("kind")
    words = plain_words(words)
    folded = re.sub(r"[ .!?…]+$", "", words.lower())
    key = hashlib.sha256(f"{kind}\0{folded}\0{own}".encode()).hexdigest()[:20]
    entry = {"key": key, "kind": kind, "words": words, "pass": pass_id, "at": at, "published_at": None}
    evidence = evidence_ref(evidence)
    if evidence:
        entry["evidence"] = evidence
    return entry


def runner_line(pass_id, cause, status, started):
    woke = CAUSES.get(cause, "the runner")
    ending = "ran to its end" if status == 0 else f"stopped early with exit {status}; the next pass picks up"
    seat = "Specialist" if pass_id.startswith("specialist-") else "Manager"
    return f"{seat} pass at {started:%H:%M} UTC, woken by {woke}, {ending}."


def agent_lines(company, pass_id, at, log, locked_at):
    path = company / "passes" / f"{pass_id}.account.json"
    if not path.is_file() or path.is_symlink():
        return []
    try:
        # Pass names resolve to seconds. A reused folder can already have a file with this name.
        if locked_at is not None and path.stat().st_mtime_ns <= locked_at:
            log({"refused": "old_account_file"})
            return []
        raw = json.loads(path.read_text(encoding="utf-8"))
        items = raw.get("items") if isinstance(raw, dict) else None
        if not isinstance(items, list):
            raise ValueError
    except (OSError, ValueError):
        log({"refused": "account_file"})
        return []
    kept = []
    for index, row in enumerate(items[:ITEMS_PER_PASS]):
        try:
            if not isinstance(row, dict) or set(row) - {"kind", "words", "evidence"}:
                raise Refused("fields")
            kept.append(item(row.get("kind"), row.get("words"), row.get("evidence"), pass_id, at))
        except Refused as refusal:
            log({"refused": str(refusal), "index": index})
    if len(items) > ITEMS_PER_PASS:
        log({"refused": "too_many", "dropped": len(items) - ITEMS_PER_PASS})
    return kept


def write_json(path, data):
    temporary = path.with_name(f".{path.name}.{os.getpid()}")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=1)
        handle.write("\n")
    os.replace(temporary, path)


def merge(ledger_path, day, lines):
    ledger = json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.exists() else {"date": day, "items": []}
    known = {entry["key"] for entry in ledger["items"]}
    added = 0
    for entry in lines:
        if entry["key"] in known:
            continue
        ledger["items"].append(entry)
        known.add(entry["key"])
        added += 1
    write_json(ledger_path, ledger)
    return ledger, added


def publication_admitted(company, desktop):
    policy = company / "pass-policy.json"
    try:
        if not stat.S_ISREG(policy.lstat().st_mode):
            return False
        settings = json.loads(policy.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return desktop
    except (OSError, ValueError):
        return False
    return isinstance(settings, dict) and settings.get("publish_daily_account", desktop) is True


def post(company, folder, day, pass_id, entries, desktop=False):
    """One account.post call through the company's paired rer; returns (ok, code, refused path)."""
    args = {"date": day, "pass": pass_id,
            "items": [{k: e[k] for k in ("key", "kind", "words", "evidence") if k in e} for e in entries]}
    request = folder / f".post-{pass_id}.json"
    write_json(request, args)
    try:
        rer = ([os.environ["RER_STARTER_NODE"], os.environ["RER_STARTER_RER"]] if desktop
               else [os.environ.get("RER_BIN", "rer")])
        done = subprocess.run([*rer, "business", "call", ACCOUNT_TOOL, "--args", f"@{request}", "--json"],
                              cwd=company, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return False, "rer_unavailable", ""
    finally:
        request.unlink(missing_ok=True)
    try:
        answer = json.loads(done.stdout.strip().splitlines()[-1]) if done.stdout.strip() else {}
    except ValueError:
        answer = {}
    if done.returncode == 0:
        if desktop and not (isinstance(answer, dict) and answer.get("date") == day
                            and all(type(answer.get(k)) is int and answer[k] >= 0 for k in ("added", "unchanged"))
                            and answer["added"] + answer["unchanged"] == len(entries)):
            return False, "account_unconfirmed", ""
        return True, "ok", ""
    code = answer.get("code") if isinstance(answer, dict) else None
    if isinstance(code, str) and re.fullmatch(r"[a-z0-9_.-]{1,60}", code):
        return False, code, str(answer.get("path", ""))[:40]
    # A door the Business does not serve yet is an MCP parameter error with no code: keep rer's own first line, cut short.
    said = re.sub(r"[^A-Za-z0-9 :._-]", "", (done.stderr.strip().splitlines() or [""])[0])[:80].strip()
    return False, f"exit_{done.returncode}" + (f": {said}" if said else ""), ""


def publish_pass(company, ledger_path, ledger, lines, stamp, log):
    # Only fresh objects, even if a previous pairing left the same key with different evidence.
    # One pass fits in one request. Only lines actually appended to the ledger can acquire a stamp.
    current = {}
    for entry in lines:
        current.setdefault(entry["key"], entry)
    day = ledger_path.stem
    ok, code, _ = post(company, ledger_path.parent, day, lines[0]["pass"], list(current.values()), desktop=True)
    log({"date": day, "posted": len(current), "result": code})
    if ok:
        for entry in current.values():
            entry["published_at"] = stamp
        write_json(ledger_path, ledger)


def publish_day(company, ledger_path, stamp, log):
    """Return whether to continue to later days. Only a broader refusal stops the sweep."""
    day = ledger_path.stem
    folder = ledger_path.parent
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    accepted = {entry["key"] for entry in ledger["items"] if entry.get("published_at")}
    by_pass = {}
    for entry in ledger["items"]:
        if not entry.get("published_at") and not entry.get("refused"):
            by_pass.setdefault(entry["pass"], []).append(entry)
    for pass_id, entries in by_pass.items():
        while entries:
            room = POST_DAY_MAX - len(accepted)
            if room <= 0:
                log({"date": day, "skipped": "account_full"})
                return True
            batch = entries[:min(POST_BATCH, room)]
            ok, code, path = post(company, folder, day, pass_id, batch)
            log({"date": day, "posted": len(batch), "result": code, **({"path": path} if path else {})})
            line = re.fullmatch(r"items\[(\d+)\](?:\.\w+)?", path)
            if ok:
                for entry in batch:
                    entry["published_at"] = stamp
                    accepted.add(entry["key"])
                entries = entries[len(batch):]
            elif code == "account_arguments_invalid" and line and int(line[1]) < len(batch):
                batch[int(line[1])]["refused"] = path
                entries = [entry for entry in entries if not entry.get("refused")]
            elif code == "account_arguments_invalid":
                break
            elif code == "account_full":
                # The whole batch was declined. No individual key is known to be invalid.
                return True
            else:
                return False
            write_json(ledger_path, ledger)
    return True


def publish(company, folder, now, log):
    oldest = (now - timedelta(days=POST_DAYS_PAST)).strftime("%Y-%m-%d")
    newest = (now + timedelta(days=POST_DAYS_AHEAD)).strftime("%Y-%m-%d")
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    for ledger_path in sorted(folder.glob("????-??-??.json")):
        day = ledger_path.stem
        if not oldest <= day <= newest:
            continue
        if not publish_day(company, ledger_path, stamp, log):
            break


def main(argv):
    if len(argv) != 4:
        sys.exit("usage: daily-account.py COMPANY PASS_ID CAUSE AGENT_EXIT")
    company, pass_id, cause, status = Path(argv[0]).resolve(), argv[1], argv[2], int(argv[3])
    matched = PASS_ID.match(pass_id)
    if not matched:
        sys.exit("daily-account.py: refused: not a pass id")
    started = datetime.strptime("".join(matched.groups()), "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    at = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    folder = company / "passes" / "account"
    folder.mkdir(mode=0o700, exist_ok=True)
    day = started.strftime("%Y-%m-%d")

    def log(record):
        with (folder / "publish.log").open("a", encoding="utf-8") as handle:
            print(json.dumps({"at": at, "pass": pass_id, **record}), file=handle)

    # Legacy joined computers use the same starter file without the desktop flag.
    settings = os.environ.get("RER_STARTER_SETTINGS")
    desktop = (os.environ.get("RER_DESKTOP_AGENT") == "1"
               or bool(settings) and Path(settings).resolve() == company / ".rer-home/business/starter.json")
    pass_lock = company / "passes" / (".specialist-lock" if pass_id.startswith("specialist-") else ".lock")
    locked_at = pass_lock.stat().st_mtime_ns if desktop and pass_lock.is_dir() else None
    lines = [item("evidence", runner_line(pass_id, cause, status, started), pass_id, pass_id, at, own=pass_id)]
    lines += agent_lines(company, pass_id, at, log, locked_at)
    with (folder / ".ledger.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        ledger_path = folder / f"{day}.json"
        ledger, added = merge(ledger_path, day, lines)
        log({"date": day, "added": added})
        if not publication_admitted(company, desktop):
            log({"publication": "held"})
        elif not desktop:
            publish(company, folder, now, log)
        elif not settings or locked_at is None or os.environ.get("RER_PASS_ACTIVE") != "yes":
            log({"publication": "inactive"})
        elif not Path(settings).is_file() or Path(settings).stat().st_mtime_ns > locked_at:
            # Disconnect removes this file. A replacement pairing writes its own.
            log({"publication": "starter_changed"})
        else:
            publish_pass(company, ledger_path, ledger, lines, at, log)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
