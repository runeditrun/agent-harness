"""The company's daily account: what its manager did, what came of it, what waits and the evidence, one dated account a day.

run-pass.sh runs this after each pass's agent ends, still holding passes/.lock, without a model:

    python3 -I daily-account.py COMPANY PASS_ID CAUSE AGENT_EXIT

1. The runner's own line: the pass ran, what woke it and how it ended (observed here, never written by the agent).
2. The agent's lines from passes/<PASS_ID>.account.json, {"items": [{"kind", "words", "evidence"?}]}, each checked here.
3. Both merge into passes/account/<YYYY-MM-DD>.json (the pass's UTC day), keyed by kind and words: a repeated pass, a
   resumed pass or a restart that writes the same line adds nothing. The private ledger keeps every line of the day.
4. If company policy admits publication, the Business's bounded day shows what fits (plan): it holds DAY_MAX items and
   never changes one it holds, so material lines go first, routine runner lines wait for the day's end, and the last
   slot is kept for a notice that the rest stays in this private record. Each day starts from what the Business already
   holds (account.read), so a post committed before a crash is acknowledged, not resent. No line is ever mailed.

The log records counts and refusal codes, never the words.
"""

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import account_door  # noqa: E402


KINDS = ("did", "outcome", "decision", "evidence")
# Publication order when a day cannot show everything: what waits on the owner and what came of the work first.
RANK = {"decision": 0, "outcome": 1, "did": 2, "evidence": 3}
WORDS_MAX = 200
EVIDENCE_MAX = 120
ITEMS_PER_PASS = 20
# The Business holds at most this many items a day (account_full past it).
DAY_MAX = 60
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
NOTICE_WORDS = "More of this day's account is kept in the company's private daily record than the Business can show."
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


def agent_lines(company, pass_id, at, log):
    path = company / "passes" / f"{pass_id}.account.json"
    if not path.is_file() or path.is_symlink():
        return []
    try:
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
    """Every checked line joins the private ledger: the Business's bounded day decides only what it shows (plan)."""
    ledger = json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.exists() else {"date": day, "items": []}
    known = {entry["key"] for entry in ledger["items"]}
    fresh = [entry for entry in lines if entry["key"] not in known and not known.add(entry["key"])]
    ledger["items"] += fresh
    write_json(ledger_path, ledger)
    return len(fresh)


def publication_admitted(company):
    policy = company / "pass-policy.json"
    if policy.is_symlink() or not policy.is_file():
        return False
    try:
        settings = json.loads(policy.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(settings, dict) and settings.get("publish_daily_account") is True


def runner_owned(entry):
    """The runner's own line is keyed with its pass id, so its key proves it, for legacy ledgers too."""
    return entry["kind"] == "evidence" and entry["key"] == item("evidence", entry["words"], None, "", "", own=entry["pass"])["key"]


def routine(entry):
    """A runner line for a pass that ran to its end says nothing the pass's own lines do not; one that stopped early does."""
    return runner_owned(entry) and entry["words"].endswith(", ran to its end.")


def notice(day, pass_id, at):
    return item("evidence", NOTICE_WORDS, f"passes/account/{day}.json", pass_id, at, own="notice")


NOTICE_KEY = notice("2000-01-01", "", "")["key"]


def plan(items, held, settled):
    """What one day can still show. `held` is every key the Business holds for the day; it never changes or drops one.

    Content may take DAY_MAX - 1 items; the last slot is kept for the notice, posted only when a line cannot be shown.
    Material lines (the agent's, and a runner line for a pass that stopped early) go first, decisions and outcomes ahead.
    Routine runner lines wait for the day's end and then go only if all of them fit, so the room they would take stays
    free for a material line that arrives late (a resumed pass, a recovered one). Answers (send, unfit, waiting)."""
    pending = [e for e in items if not e.get("published_at") and not e.get("refused") and e["key"] not in held]
    material = sorted((e for e in pending if not routine(e) and e["key"] != NOTICE_KEY), key=lambda e: RANK[e["kind"]])
    waiting = [e for e in pending if routine(e)]
    room = max(0, DAY_MAX - 1 - len(held - {NOTICE_KEY}))
    send, unfit = material[:room], material[room:]
    if settled and not unfit and len(waiting) <= room - len(send):
        send, waiting = send + waiting, []
    elif settled:
        unfit, waiting = unfit + waiting, []
    return send, unfit, waiting


def publish(company, folder, now, log):
    """For each day the Business still takes, acknowledge what it already holds, then post what the plan admits, a pass at a
    time. A refused line is set aside by reason and the rest go on; any other refusal stops until the next pass."""
    oldest = (now - timedelta(days=POST_DAYS_PAST)).strftime("%Y-%m-%d")
    newest = (now + timedelta(days=POST_DAYS_AHEAD)).strftime("%Y-%m-%d")
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    for ledger_path in sorted(folder.glob("????-??-??.json")):
        day = ledger_path.stem
        if not oldest <= day <= newest:
            continue
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        if all(entry.get("published_at") or entry.get("refused") for entry in ledger["items"]):
            continue
        held, code = account_door.held_keys(company, folder, day)
        if held is None:
            log({"date": day, "read": code})
            return
        acknowledged = [e for e in ledger["items"] if not e.get("published_at") and e["key"] in held]
        for entry in acknowledged:
            entry["published_at"] = stamp
        settled = now.strftime("%Y-%m-%d") > day
        send, unfit, waiting = plan(ledger["items"], held, settled)
        if unfit and NOTICE_KEY not in held and len(held) + len(send) < DAY_MAX:
            line = next((e for e in ledger["items"] if e["key"] == NOTICE_KEY), None)
            if not line:
                line = notice(day, max(e["pass"] for e in unfit), stamp)
                ledger["items"].append(line)
            send.append(line)
        log({"date": day, "held": len(held), "acknowledged": len(acknowledged), "sending": len(send),
             "kept_private": len(unfit), "waiting": len(waiting)})
        write_json(ledger_path, ledger)
        by_pass = {}
        for entry in send:
            by_pass.setdefault(entry["pass"], []).append(entry)
        for pass_id, entries in by_pass.items():
            while entries:
                batch = entries[:POST_BATCH]
                ok, code, path = account_door.post(company, folder, day, pass_id, batch)
                log({"date": day, "posted": len(batch), "result": code, **({"path": path} if path else {})})
                line = re.fullmatch(r"items\[(\d+)\](?:\.\w+)?", path)
                if ok:
                    for entry in batch:
                        entry["published_at"] = stamp
                    entries = entries[len(batch):]
                elif code == "account_arguments_invalid" and line and int(line[1]) < len(batch):
                    batch[int(line[1])]["refused"] = path
                    entries = [entry for entry in entries if not entry.get("refused")]
                elif code == "account_arguments_invalid":
                    break
                else:
                    write_json(ledger_path, ledger)
                    return
                write_json(ledger_path, ledger)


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

    lines = [item("evidence", runner_line(pass_id, cause, status, started), pass_id, pass_id, at, own=pass_id)]
    lines += agent_lines(company, pass_id, at, log)
    added = merge(folder / f"{day}.json", day, lines)
    log({"date": day, "added": added})
    if publication_admitted(company):
        publish(company, folder, now, log)
    else:
        log({"publication": "held"})
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
