"""The company's Today ledger: what this record asked, and which answers it has acted on, so each answer is acted on once.

usage: answers.py RECORD asked NEED_FILE        record the decision before reporting it (--need @NEED_FILE)
       answers.py RECORD pending < HANDOVER     the answers to act on now, from `rer business call read_handover --json`
       answers.py RECORD acted CLASS REQUEST_ID ANSWER DID   record what the answer changed, once

Ledgers are RECORD/decisions/asked.jsonl and acted.jsonl. Exit 3 refuses: a changed proposal under an asked request_id,
or a second act on one answer.
"""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from policy_revision import valid_binding

ANSWERS = {"yes", "no", "always", "covered"}
PROPOSAL = ("words", "action", "default")


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def append(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as ledger:
        print(json.dumps(row, sort_keys=True), file=ledger)


def refuse(message):
    print(f"answers.py: refused: {message}", file=sys.stderr)
    sys.exit(3)


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def key(row):
    return row["class"], row["request_id"]


def matches_answer(mine, answer):
    if mine["class"] == "policy_revision":
        # Platform supplies the displayed words. The immutable binding identifies the owner's choice.
        binding = answer.get("policy_revision")
        return answer["answer"] in {"yes", "no"} and valid_binding(binding) and mine.get("policy_revision") == binding
    return all(mine.get(field) == answer.get(field) for field in ("words", "default"))


def main():
    record, command, *args = sys.argv[1:]
    asked_path, acted_path = Path(record) / "decisions/asked.jsonl", Path(record) / "decisions/acted.jsonl"
    asked = {key(row): row for row in rows(asked_path)}
    acted = {key(row): row for row in rows(acted_path)}
    if command == "asked":
        need = json.loads(Path(args[0]).read_text())
        if need.get("kind") != "decision" or not need.get("request_id") or not need.get("class"):
            refuse("a Today decision needs kind decision, a class and a stable request_id")
        proposal = {field: need.get(field) for field in ("class", "request_id", *PROPOSAL, "because")}
        if need["class"] == "policy_revision":
            if not valid_binding(need.get("policy_revision")):
                refuse("record the complete owner-bound policy proposal")
            proposal["policy_revision"] = need["policy_revision"]
        before = asked.get(key(need))
        if before and any(before.get(field) != need.get(field) for field in (*PROPOSAL, "policy_revision")):
            refuse("this request_id already names a different proposal; use a new request_id")
        if not before:
            append(asked_path, {"t": now(), **proposal})
    elif command == "pending":
        handover = json.load(sys.stdin)
        ours, foreign = [], []
        for answer in handover.get("decision_answers") or []:
            if answer.get("answer") not in ANSWERS or not answer.get("request_id"):
                continue
            mine = asked.get(key(answer))
            if not mine or not matches_answer(mine, answer):
                foreign.append({field: answer.get(field) for field in ("id", "class", "request_id", "answer", "at")})
            elif key(answer) not in acted:
                ours.append({**{field: answer.get(field) for field in ("id", "class", "request_id", "answer", "at")},
                             "action": mine["action"], "words": mine["words"]})
        print(json.dumps({"act": sorted(ours, key=lambda row: row["at"]), "not_ours": foreign}, indent=1))
    elif command == "acted":
        cls, request_id, answer, did = args
        if (cls, request_id) not in asked:
            refuse("this record did not ask that decision")
        if (cls, request_id) in acted:
            refuse("already acted on " + json.dumps(acted[(cls, request_id)], sort_keys=True))
        if cls == "policy_revision" and answer not in {"yes", "no"}:
            refuse("an owner-bound policy decision requires yes or no")
        if answer not in ANSWERS:
            refuse("answer is yes, no, always or covered")
        append(acted_path, {"t": now(), "class": cls, "request_id": request_id, "answer": answer, "did": did})
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
