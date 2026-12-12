"""A pass's daily account through run-pass.sh, with the model and the Business (rer) faked at their edges."""

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest


RUN_PASS = Path(__file__).resolve().parent.parent / "run-pass.sh"

# The model: writes the account lines the test hands it for this pass, then exits with the test's status.
AGENT = """#!/bin/bash
pass_id=$(grep -Eo '(manager|specialist)-[0-9]{8}T[0-9]{6}Z' | head -1)
[ -f "$PWD/lines.json" ] && cp "$PWD/lines.json" "passes/$pass_id.account.json"
exit "$(cat "$PWD/agent-exit" 2>/dev/null || echo 0)"
"""
# Record attempts by day and accepted requests in full. The door can refuse one date or all writes.
RER = """#!/bin/bash
if [ "$1 $2 $3" = "business call read_handover" ]; then
  cat "$PWD/handover-reply.json"
  exit
fi
[ "$1 $2 $3" = "business call account.post" ] || exit 9
[ "$4" = --args ] || exit 9
day=$(python3 -c 'import json, sys; print(json.load(sys.stdin)["date"])' < "${5#@}") || exit 9
printf '%s\\n' "$day" >> "$PWD/attempts"
if [ -f "$PWD/door-closed" ]; then echo '{"code":"tool_unknown"}'; exit 1; fi
if [ -f "$PWD/$day.full" ]; then echo '{"code":"account_full"}'; exit 1; fi
if [ -f "$PWD/short-count" ]; then printf '{"date":"%s","added":1,"unchanged":0}' "$day"; exit 0; fi
tr -d '\n' < "${5#@}" >> "$PWD/posted.jsonl"; echo >> "$PWD/posted.jsonl"
python3 -c 'import json, sys; a=json.load(sys.stdin); print(json.dumps(dict(date=a["date"], added=len(a["items"]), unchanged=0)))' < "${5#@}"
"""


class DailyAccountTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.company = Path(scratch.name).resolve()
        bin_dir = self.company / "bin"
        bin_dir.mkdir()
        for name, body in (("claude", AGENT), ("rer", RER)):
            (bin_dir / name).write_text(body)
            (bin_dir / name).chmod(0o755)
        self.env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(self.company)}

    def lines(self, items):
        (self.company / "lines.json").write_text(json.dumps({"items": items}))

    def admit(self):
        (self.company / "pass-policy.json").write_text('{"publish_daily_account":true}')

    def run_pass(self, status=0, specialist=False):
        time.sleep(1.1)  # A new pass id each pass, as the lock makes certain in use.
        (self.company / "agent-exit").write_text(str(status))
        args = ["/bin/bash", str(RUN_PASS), str(self.company), "claude", "--user"]
        if specialist:
            args.append("--specialist")
        done = subprocess.run(args, input='[{"kind":"check_down"}]' if specialist else None,
                              env=self.env, capture_output=True, text=True, timeout=60)
        self.assertFalse((self.company / ("passes/.specialist-lock" if specialist else "passes/.lock")).exists())
        return done.returncode

    def posted(self):
        path = self.company / "posted.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []

    def ledger(self):
        days = sorted((self.company / "passes/account").glob("????-??-??.json"))
        return json.loads(days[-1].read_text())

    def test_empty_manager_and_specialist_keep_only_private_run_evidence(self):
        self.admit()
        self.assertEqual(self.run_pass(), 0)
        self.lines([])
        self.assertEqual(self.run_pass(status=3, specialist=True), 3)
        folder = self.company / "passes/account"
        self.assertFalse(list(folder.glob("*.json")))
        self.assertFalse((self.company / "attempts").exists())
        log = [json.loads(line) for line in (folder / "publish.log").read_text().splitlines()]
        self.assertEqual([(r["pass"].split("-")[0], r["cause"], r["exit"]) for r in log if "exit" in r],
                         [("manager", "scheduled", 0), ("specialist", "specialist", 3)])
        self.assertEqual([r["added"] for r in log if "added" in r], [0, 0])

    def test_desktop_posts_only_fresh_lines_through_its_launcher_and_obeys_stop(self):
        line = {"kind": "outcome", "words": "You can now review draft replies in the support queue."}
        self.lines([{**line, "evidence": "tools/old.md"}])
        self.assertEqual(self.run_pass(), 0)
        previous = self.ledger()["items"]

        settings = self.company / "starter.json"
        settings.write_text(json.dumps({"folder": str(self.company), "env": {},
                                        "agent": {"kind": "claude", "bin": str(self.company / "bin/claude")}}))
        self.env.update(RER_DESKTOP_AGENT="1", RER_STARTER_SETTINGS=str(settings), RER_RELEASE_LAUNCHER_READY="no",
                        RER_STARTER_NODE="/bin/bash", RER_STARTER_RER=str(self.company / "bin/rer"), RER_BIN="/missing")
        handover = self.company / "handover-reply.json"
        handover.write_text('{"stopped":false,"sessions":[]}')
        self.lines([])
        self.assertEqual(self.run_pass(), 0)
        self.assertFalse((self.company / "attempts").exists())
        self.assertFalse((self.company / "passes/account-errors.log").read_bytes())

        fresh = {"kind": "outcome", "words": "You can now assign replies to a teammate."}
        self.lines([{**line, "evidence": "tools/current.md"}, fresh])
        self.assertEqual(self.run_pass(status=3), 3)
        [sent] = self.posted()
        self.assertEqual([row.get("evidence") for row in sent["items"]], ["tools/current.md", None])
        rows = self.ledger()["items"]
        self.assertEqual(rows[:-1], previous)
        self.assertEqual(rows[-1]["words"], fresh["words"])
        self.assertTrue(rows[-1]["published_at"])

        self.admit()
        handover.write_text('{"stopped":true,"sessions":[]}')
        self.lines([{"kind": "outcome", "words": "Your reply history is searchable."}])
        self.assertEqual(self.run_pass(), 0)
        self.assertEqual(self.posted(), [sent])
        self.assertIsNone(self.ledger()["items"][-1]["published_at"])

    def test_pass_lines_reach_the_account_once_and_private_lines_stay_out(self):
        self.admit()
        self.lines([
            {"kind": "did", "words": "You can now see failed checks on the status page.", "evidence": "tools/uptime.md"},
            {"kind": "decision", "words": "Should the night shift receive outage alerts?"},
            {"kind": "outcome", "words": "Mailed the summary to someone@example.com."},
            {"kind": "outcome", "words": "Read https://status.example.com and it answered."},
        ])
        self.assertEqual(self.run_pass(status=3), 3, "the pass's own exit reaches the starter unchanged")
        first = self.posted()
        self.assertEqual(len(first), 1)
        sent = first[0]["items"]
        self.assertEqual([i["kind"] for i in sent], ["did", "decision"])
        self.assertEqual(sent[0]["evidence"], "tools/uptime.md")
        self.assertNotIn("example.com", json.dumps(first))
        self.assertRegex(first[0]["pass"], r"^manager-\d{8}T\d{6}Z$")
        self.assertEqual(first[0]["date"], self.ledger()["date"])
        refusals = (self.company / "passes/account/publish.log").read_text()
        self.assertIn('"refused": "words_contact"', refusals)
        self.assertIn('"refused": "words_link"', refusals)
        self.assertNotIn("example.com", refusals)

        # A later pass repeating the same results adds nothing.
        saved = self.ledger()
        self.assertEqual(self.run_pass(), 0)
        self.assertEqual(self.posted(), first)
        self.assertEqual(self.ledger(), saved)

    def test_a_closed_door_keeps_lines_pending_until_a_later_pass(self):
        self.admit()
        (self.company / "door-closed").write_text("")
        result = {"kind": "outcome", "words": "The checkout is accepting orders again."}
        self.lines([result])
        self.assertEqual(self.run_pass(specialist=True), 0)
        self.assertEqual(self.posted(), [])
        self.assertTrue(all(item["published_at"] is None for item in self.ledger()["items"]))
        self.assertIn('"result": "tool_unknown"', (self.company / "passes/account/publish.log").read_text())

        (self.company / "door-closed").unlink()
        (self.company / "lines.json").unlink()
        self.assertEqual(self.run_pass(), 0)
        [sent] = self.posted()
        self.assertTrue(sent["pass"].startswith("specialist-"))
        [item] = sent["items"]
        self.assertEqual((item["kind"], item["words"]), (result["kind"], result["words"]))
        self.assertTrue(all(item["published_at"] for item in self.ledger()["items"]))

    def test_managed_drains_a_long_day_once_in_original_passes(self):
        folder = self.company / "passes/account"
        folder.mkdir(parents=True)
        yesterday = datetime.now(timezone.utc).date() - timedelta(days=1)
        day = yesterday.isoformat()
        older = folder / f"{day}.json"
        items = [{"key": f"{n:020x}", "kind": "outcome", "words": f"Checked queue {n}.",
                  "pass": f"manager-{yesterday:%Y%m%d}T12{n // 20:02}00Z",
                  "published_at": f"{day}T13:00:00Z" if n < 65 else None} for n in range(145)]
        # An old pending runner entry must still travel with its original identity.
        items[-1].update(kind="evidence", evidence=items[-1]["pass"])
        older.write_text(json.dumps({"date": day, "items": items}))
        self.admit()
        self.assertEqual(self.run_pass(), 0)
        posts = self.posted()
        self.assertEqual([(call["date"], call["pass"], row["key"]) for call in posts for row in call["items"]],
                         [(day, row["pass"], row["key"]) for row in items[65:]])
        self.assertEqual(posts[-1]["items"][-1]["evidence"], items[-1]["pass"])
        saved = json.loads(older.read_text())["items"]
        self.assertEqual(saved[:65], items[:65])
        self.assertTrue(all(row["published_at"] for row in saved))
        self.assertEqual(self.run_pass(), 0)
        self.assertEqual(self.posted(), posts)

    def test_managed_short_count_leaves_the_batch_pending(self):
        self.admit()
        self.lines([{"kind": "outcome", "words": "The queue is clear."},
                    {"kind": "outcome", "words": "The reports are ready."}])
        (self.company / "short-count").touch()
        self.assertEqual(self.run_pass(), 0)
        self.assertEqual([row["published_at"] for row in self.ledger()["items"]], [None, None])
        self.assertIn("account_unconfirmed", (self.company / "passes/account/publish.log").read_text())

    def test_full_day_waits_without_blocking_newer_passes(self):
        folder = self.company / "passes/account"
        folder.mkdir(parents=True)
        yesterday = datetime.now(timezone.utc).date() - timedelta(days=1)
        day = yesterday.isoformat()
        older = folder / f"{day}.json"
        items = [{"key": seat, "kind": "outcome", "words": f"Checked the {seat} queue.",
                  "pass": f"{seat}-{yesterday:%Y%m%d}T120000Z", "published_at": None}
                 for seat in ("manager", "specialist")]
        older.write_text(json.dumps({"date": day, "items": items}))
        attempts = self.company / "attempts"
        self.admit()
        closed = self.company / "door-closed"
        closed.touch()
        self.lines([{"kind": "outcome", "words": "Invoices are ready."}])
        self.assertEqual(self.run_pass(), 0)
        self.assertEqual(attempts.read_text().splitlines(), [day])
        self.assertEqual(self.posted(), [])

        closed.unlink()
        self.lines([{"kind": "outcome", "words": "Receipts are ready."}])
        (self.company / f"{day}.full").touch()
        self.assertEqual(self.run_pass(), 0)
        today = self.ledger()["date"]
        self.assertEqual(attempts.read_text().splitlines(), [day, day, today, today])
        self.assertEqual(json.loads(older.read_text())["items"], items)
        self.assertEqual([call["date"] for call in self.posted()], [today, today])
        self.assertTrue(all(item["published_at"] for item in self.ledger()["items"]))

    def test_held_passes_collect_without_attempting_and_admission_drains_eligible_days(self):
        self.lines([{"kind": "outcome", "words": "You can download recordings."}])
        policy = self.company / "pass-policy.json"
        attempts = self.company / "attempts"
        self.assertEqual(self.run_pass(status=3), 3)
        policy.write_text('{"publish_daily_account":"true"}')
        self.assertEqual(self.run_pass(), 0)
        self.assertFalse(attempts.exists())
        ledger = self.ledger()
        self.assertEqual(len(ledger["items"]), 1)
        self.assertTrue(all(item["published_at"] is None for item in ledger["items"]))

        old_day = (datetime.now(timezone.utc) - timedelta(days=6)).date().isoformat()
        expired = self.company / "passes/account" / f"{old_day}.json"
        expired.write_text(json.dumps({**ledger, "date": old_day}))
        self.admit()
        self.assertEqual(self.run_pass(), 0)
        self.assertEqual({call["date"] for call in self.posted()}, {ledger["date"]})
        self.assertEqual(sum(len(call["items"]) for call in self.posted()), 1)
        self.assertTrue(all(item["published_at"] for item in self.ledger()["items"]))
        self.assertEqual(json.loads(expired.read_text())["items"], ledger["items"])

        policy.unlink()
        self.lines([{"kind": "outcome", "words": "You can search recordings."}])
        sent = attempts.read_bytes()
        self.assertEqual(self.run_pass(), 0)
        self.assertEqual(attempts.read_bytes(), sent)
        self.assertEqual(sum(item["published_at"] is None for item in self.ledger()["items"]), 1)


if __name__ == "__main__":
    unittest.main()
