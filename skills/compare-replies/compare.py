#!/usr/bin/env python3
"""Show what a manager would have sent, passed on or held had sending been on, beside what actually happened, from its
own evidence file.

  compare.py template                      print an empty evidence file to fill in
  compare.py build EVIDENCE [--out DIR]    check it and write comparison.md, comparison.html and counts.json
  compare.py drafts EVIDENCE [--out DIR]   check it and write your own drafts alone, each file one answer to the owner

Reads only EVIDENCE and writes only those files, in a new folder it makes for this build (default
work/comparisons/<UTC time>; --out names a folder that does not exist yet). Earlier results are never overwritten.
No network, no other process; this command sends nothing.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True  # the pack is read-only data: a compiled file in it reads as a change
sys.path.insert(0, str(Path(__file__).resolve().parent))
from replies_evidence import Refused, load  # noqa: E402
from replies_drafts import LIMIT, parts, units  # noqa: E402
from replies_page import page  # noqa: E402
from replies_render import PER_TURN, answer_lines, counts, markdown, tally_lines  # noqa: E402

PACK = Path(__file__).resolve().parents[2]
TEMPLATE = {
    "company": "",
    "window": {"from": "YYYY-MM-DD", "to": "YYYY-MM-DD"},
    "read_note": "What you read, with which access, how far back it reached, and what you could not read",
    "scripts_read": "what you read of what the owner's own scripts sent: which log, days and people; leave empty if nothing",
    "needs_from_owner": ["anything else only the owner can give; the page itself asks for their scripts' send log where needed"],
    "keep_local": ["names, addresses and words of customers and prospects your drafts still carry"],
    "turns": [{
        "thread": "the conversation, as its source names it",
        "turn": "this message within it, as its source names it",
        "outbound": "prospect | subscriber | customer when you would have started it; leave out when they wrote in",
        "received_at": "YYYY-MM-DDTHH:MM:SSZ (or +HH:MM), YYYY-MM-DD when only the day is known, or null",
        "source": "where you read it",
        "desk": "optional: the desk's name, the same on every turn from it; left out, the whole source is the desk",
        "from": "",
        "customer_words": "",
        "kind": "real | test | unknown",
        "kind_why": "",
        "seen_answer_first": "yes | no | unknown",
        "mine": {"action": "reply | send | do | pass | hold | nothing | unknown", "words": "", "to": "", "why": "",
                 "people": "how many people, when one message goes to a list: a number, or unknown; left out for one person",
                 "would_send_at": "YYYY-MM-DDTHH:MM:SSZ, YYYY-MM-DD or null",
                 "drafted_at": "YYYY-MM-DDTHH:MM:SSZ, YYYY-MM-DD or null"},
        "actual": {"recorded": "yes | no | unknown", "attempted": "yes | no | unknown", "held": "yes | no | unknown",
                   "delivered": "yes | no | unknown", "words": "", "by": "",
                   "reply_id": "a later public staff answer you take as this turn's reply, as its source names it",
                   "at": "YYYY-MM-DDTHH:MM:SSZ, YYYY-MM-DD or null", "note": ""},
        "same": "same | partly | different | unknown",
        "same_note": "",
        "collides": "yes | no | unknown",
        "collides_why": "what the owner's script sent this person and when, or why it is not known",
        "gaps": "",
    }],
}


def inside(path, root):
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def in_git_tree(path):
    return any((p / ".git").exists() for p in (path, *path.parents))


def write(path, text):
    """A new file only this user can read; never an existing one."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)


def fresh_folder(out, now):
    """A folder made now, readable by this user alone, so no earlier result is overwritten or shares its mode."""
    if out:
        target = Path(out).resolve()
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        target.mkdir(mode=0o700)
        return target
    base = (Path("work") / "comparisons").resolve()
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = now.strftime("%Y-%m-%dT%H%M%SZ")
    for n in range(1, 1000):
        target = base / (stamp if n == 1 else f"{stamp}-{n}")
        try:
            target.mkdir(mode=0o700)
            return target
        except FileExistsError:
            continue
    raise FileExistsError(base / stamp)


def existing(out):
    target = Path(out or Path("work") / "comparisons").resolve()
    print(f"Refused: {target} already exists; --out names a new folder, so no earlier result is overwritten "
          "(nothing was written, nothing was sent).", file=sys.stderr)
    return 2


def checked(evidence, out):
    """The evidence's head and turns, or None with the refusal printed: outside the pack, every problem named."""
    target = Path(out or Path("work") / "comparisons").resolve()
    if inside(target, PACK):
        print(f"Refused: {target} is inside the pack, which every company shares; write to the company's work/ folder.",
              file=sys.stderr)
        return None
    try:
        return load(evidence)
    except Refused as refused:
        print("Refused: the evidence needs these fixed (nothing was written, nothing was sent):", file=sys.stderr)
        for line in refused.problems:
            print(f"- {line}", file=sys.stderr)
        return None


def build(evidence, out):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    loaded = checked(evidence, out)
    if loaded is None:
        return 2
    head, turns = loaded
    numbers = counts(head, turns, now.isoformat().replace("+00:00", "Z"))
    try:
        target = fresh_folder(out, now)
    except FileExistsError:
        return existing(out)
    write(target / "comparison.md", markdown(head, turns, numbers) + "\n")
    write(target / "comparison.html", page(head, turns, numbers))
    write(target / "counts.json", json.dumps(numbers, indent=1, sort_keys=True) + "\n")
    print(*answer_lines(head, turns, numbers), *tally_lines(numbers), sep="\n")
    print(PER_TURN)
    checks = numbers["turns_with_checks"]
    if checks:
        places = ", ".join(str(n) for n in sorted(t["index"] for t in turns if t["checks"]))
        print(f"{checks} turn(s) carry a Check line: facts that look inconsistent as written. In the file: {places}.")
    for name in ("comparison.md", "comparison.html", "counts.json"):
        print(target / name)
    print("Words: comparison.md and comparison.html (new files, mode 0600, in a new 0700 folder). Counts only, no words "
          "or references: counts.json.")
    print("This command sent nothing and read only the evidence file. What was sent at the time is only what each "
          "turn's facts say.")
    if in_git_tree(target):
        print(f"Note: {target} is inside a git work tree; a commit there would carry the customers' words with it.",
              file=sys.stderr)
    return 0


def drafts(evidence, out):
    """The owner's view of your own drafts: plain-text answers of at most LIMIT UTF-16 units, without customers' details."""
    now = datetime.now(timezone.utc).replace(microsecond=0)
    loaded = checked(evidence, out)
    if loaded is None:
        return 2
    head, turns = loaded
    answers, total, tally = parts(head, turns)
    if not answers:
        print("No turn carries draft words (a reply, send, do, pass or hold with words); nothing was written.")
        return 0
    try:
        target = fresh_folder(out, now)
    except FileExistsError:
        return existing(out)
    for number, text in enumerate(answers, 1):
        write(target / f"drafts-{number}.txt", text)
        print(f"{target / f'drafts-{number}.txt'}  {units(text)} of {LIMIT} UTF-16 units")
    print(f"{total} draft(s) in {len(answers)} answer(s). Left out: "
          + ", ".join(f"{n} {what}" for what, n in tally.items()) + ".")
    print("Read each file before you send it: anything of a customer's or prospect's still in it goes in keep_local, "
          "then run this again. Each file is one request.reply, sent as written. This command sent nothing.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("template", help="print an empty evidence file")
    made = sub.add_parser("build", help="check the evidence and write the comparison")
    made.add_argument("evidence")
    made.add_argument("--out", help="a new folder for the three files (default work/comparisons/<UTC time>)")
    mine = sub.add_parser("drafts", help="write your own drafts alone, each file one answer to the owner")
    mine.add_argument("evidence")
    mine.add_argument("--out", help="a new folder for the files (default work/comparisons/<UTC time>)")
    args = parser.parse_args(argv)
    if args.command == "template":
        print(json.dumps(TEMPLATE, indent=1))
        return 0
    if args.command == "drafts":
        return drafts(args.evidence, args.out)
    return build(args.evidence, args.out)


if __name__ == "__main__":
    sys.exit(main())
