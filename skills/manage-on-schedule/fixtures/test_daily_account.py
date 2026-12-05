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
DAILY_ACCOUNT = RUN_PASS.with_name("daily-account.py")

# The model: writes the account lines the test hands it for this pass, then exits with the test's status.
AGENT = """#!/bin/bash
pass_id=$(grep -o 'pass id [a-z]*-[0-9TZ]*' | head -1 | cut -d' ' -f3)
[ -f "$PWD/lines.json" ] && cp "$PWD/lines.json" "passes/$pass_id.account.json"
exit "$(cat "$PWD/agent-exit" 2>/dev/null || echo 0)"
"""
# The Business: a day holds at most 60 items, keeps an item's first observation by key and answers account.read; while
# door-closed exists every call is refused with a door code. Each call's tool is appended to attempts.
RER = """#!/usr/bin/python3
import json, sys
from pathlib import Path
a = sys.argv[1:]
if a[:2] != ["business", "call"] or a[3:4] != ["--args"] or a[2] not in ("account.read", "account.post"):
    sys.exit(9)
here = Path.cwd()
with open(here / "attempts", "a") as f:
    f.write(a[2] + "\\n")
if (here / "door-closed").exists():
    print(json.dumps({"code": "tool_unknown"}))
    sys.exit(1)
args = json.loads(Path(a[4][1:]).read_text())
store = here / "business.json"
days = json.loads(store.read_text()) if store.exists() else {}
day = days.setdefault(args["date"], [])
if a[2] == "account.read":
    print(json.dumps({"date": args["date"], "items": day}))
    sys.exit(0)
with open(here / "posted.jsonl", "a") as f:
    f.write(json.dumps(args) + "\\n")
held = {row["key"] for row in day}
new = [row for row in args["items"] if row["key"] not in held]
if len(day) + len(new) > 60:
    print(json.dumps({"code": "account_full"}))
    sys.exit(1)
day += [dict(row, **{"pass": args["pass"]}) for row in new]
store.write_text(json.dumps(days))
print(json.dumps({"date": args["date"], "added": len(new), "unchanged": len(args["items"]) - len(new), "total": len(day)}))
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

    def run_pass(self, status=0):
        time.sleep(1.1)  # A new pass id each pass, as the lock makes certain in use.
        (self.company / "agent-exit").write_text(str(status))
        done = subprocess.run(["/bin/bash", str(RUN_PASS), str(self.company), "claude", "--user"],
                              env=self.env, capture_output=True, text=True, timeout=60)
        self.assertFalse((self.company / "passes/.lock").exists())
        return done.returncode

    def posted(self):
        path = self.company / "posted.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []

    def ledger(self):
        days = sorted((self.company / "passes/account").glob("????-??-??.json"))
        return json.loads(days[-1].read_text())

    def business(self, day):
        store = self.company / "business.json"
        return json.loads(store.read_text()).get(day, []) if store.exists() else []

    def account(self, pass_id, cause="wake", status=0):
        """The runner's account step for one pass id, as run-pass.sh calls it (and as a recovery replays a pass)."""
        done = subprocess.run(["python3", "-I", str(DAILY_ACCOUNT), str(self.company), pass_id, cause, str(status)],
                              env=self.env, cwd=self.company, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_pass_lines_reach_the_account_once_and_private_lines_stay_out(self):
        self.admit()
        self.lines([
            {"kind": "did", "words": "Rolled Uptime to 0.5.58 after its checks passed.", "evidence": "tools/uptime.md"},
            {"kind": "decision", "words": "Pingdom's nine checks wait on your policy answer; default yes."},
            {"kind": "outcome", "words": "Mailed the summary to someone@example.com."},
            {"kind": "outcome", "words": "Read https://status.example.com and it answered."},
        ])
        self.assertEqual(self.run_pass(status=3), 3, "the pass's own exit reaches the starter unchanged")
        first = self.posted()
        self.assertEqual(len(first), 1)
        sent = {i["kind"]: i for i in first[0]["items"]}
        self.assertEqual(sorted(sent), ["decision", "did", "evidence"])
        self.assertRegex(sent["evidence"]["words"], r"^Manager pass at \d\d:\d\d UTC, woken by its schedule, stopped early with exit 3")
        self.assertEqual(sent["did"]["evidence"], "tools/uptime.md")
        self.assertNotIn("example.com", json.dumps(first))
        self.assertRegex(first[0]["pass"], r"^manager-\d{8}T\d{6}Z$")
        self.assertEqual(first[0]["date"], self.ledger()["date"])
        refusals = (self.company / "passes/account/publish.log").read_text()
        self.assertIn('"refused": "words_contact"', refusals)
        self.assertIn('"refused": "words_link"', refusals)
        self.assertNotIn("example.com", refusals)

        # A later pass of the day writing the same lines adds only its own runner line, which waits for the day's end.
        self.run_pass()
        self.assertEqual(self.posted(), first)
        ledger = self.ledger()["items"]
        self.assertEqual(len(ledger), 4)
        self.assertEqual([i["kind"] for i in ledger if not i["published_at"]], ["evidence"])

    def test_a_closed_door_keeps_lines_pending_until_a_later_pass(self):
        self.admit()
        (self.company / "door-closed").write_text("")
        self.lines([{"kind": "did", "words": "Checked all five tools from outside; each answered."}])
        self.assertEqual(self.run_pass(), 0)
        self.assertEqual(self.posted(), [])
        self.assertTrue(all(item["published_at"] is None for item in self.ledger()["items"]))
        self.assertIn('"read": "tool_unknown"', (self.company / "passes/account/publish.log").read_text())

        (self.company / "door-closed").unlink()
        self.run_pass()
        words = [item["words"] for call in self.posted() for item in call["items"]]
        self.assertEqual(words, ["Checked all five tools from outside; each answered."])
        self.assertEqual(len(self.ledger()["items"]), 3)

    def test_held_passes_collect_without_attempting_and_admission_drains_eligible_days(self):
        self.lines([{"kind": "did", "words": "Checked the recorder site."}])
        policy = self.company / "pass-policy.json"
        attempts = self.company / "attempts"
        self.assertEqual(self.run_pass(status=3), 3)
        policy.write_text('{"publish_daily_account":"true"}')
        self.assertEqual(self.run_pass(), 0)
        self.assertFalse(attempts.exists())
        ledger = self.ledger()
        self.assertEqual(len(ledger["items"]), 3)
        self.assertTrue(all(item["published_at"] is None for item in ledger["items"]))

        folder = self.company / "passes/account"
        old_day = (datetime.now(timezone.utc) - timedelta(days=6)).date().isoformat()
        expired = folder / f"{old_day}.json"
        expired.write_text(json.dumps({**ledger, "date": old_day}))
        yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat()
        (folder / f"{yesterday}.json").write_text(json.dumps({**ledger, "date": yesterday}))
        self.admit()
        self.assertEqual(self.run_pass(), 0)
        self.assertEqual({call["date"] for call in self.posted()}, {ledger["date"], yesterday})
        # Today shows its material lines while its runner lines wait; yesterday has ended, so all of its lines go.
        self.assertEqual(len(self.business(ledger["date"])), 2)
        self.assertEqual(len(self.business(yesterday)), 3)
        self.assertEqual(json.loads(expired.read_text())["items"], ledger["items"])

        policy.unlink()
        sent = attempts.read_bytes()
        self.assertEqual(self.run_pass(), 0)
        self.assertEqual(attempts.read_bytes(), sent)
        self.assertEqual(sum(item["published_at"] is None for item in self.ledger()["items"]), 3)

    def test_a_late_pass_past_a_full_legacy_day_still_shows_its_outcome(self):
        """5 Dec's shape: 16 passes filled the old 60-line ledger (the 16th lost a line) and the 17th lost all of its lines."""
        day = (datetime.now(timezone.utc) - timedelta(days=1)).date()
        passes = [f"manager-{day:%Y%m%d}T{hour:02d}0000Z" for hour in range(17)]
        folder = self.company / "passes/account"
        for index, pass_id in enumerate(passes):
            count = 4 if index == 16 else 3 if index < 12 or index == 15 else 2
            kinds = ["decision" if index == 3 else "did", "outcome", "outcome", "outcome"]
            (self.company / "passes" / f"{pass_id}.account.json").parent.mkdir(exist_ok=True)
            (self.company / "passes" / f"{pass_id}.account.json").write_text(json.dumps({"items": [
                {"kind": kinds[n], "words": f"Pass {index} line {n} checked the recorder tool.", "evidence": pass_id}
                for n in range(count)]}))
            if index < 16:
                self.account(pass_id)
        ledger_path = folder / f"{day}.json"
        legacy = json.loads(ledger_path.read_text())
        legacy["items"] = legacy["items"][:60]  # what the old private cutoff kept
        ledger_path.write_text(json.dumps(legacy))
        self.admit()

        # The recovery: replay the two passes the cutoff refused, through the ordinary account step.
        self.account(passes[15])
        self.account(passes[16])
        shown = self.business(day.isoformat())
        ledger = json.loads(ledger_path.read_text())["items"]
        self.assertEqual(len(ledger), 67)  # 66 lines and the notice, all private
        late = [row for row in shown if row["pass"] == passes[16]]
        self.assertEqual(sorted(row["kind"] for row in late), ["did", "outcome", "outcome", "outcome"])
        self.assertTrue(all(row["evidence"] == passes[16] for row in late))
        # Every material line shows (49) with the notice; the 17 routine runner lines stay private, keeping 10 slots free.
        self.assertEqual(len(shown), 50)
        self.assertEqual(sum(row["kind"] == "decision" for row in shown), 1)
        self.assertEqual(sum(1 for row in shown if "private daily record" in row["words"]), 1)
        self.assertEqual({row["key"] for row in shown}, {row["key"] for row in ledger if row["published_at"]})

        # A repeat, and an interruption after the Business committed but before the ledger noted it, post nothing again.
        posts = len(self.posted())
        self.account(passes[16])
        for row in ledger:
            row["published_at"] = None
        ledger_path.write_text(json.dumps({"date": day.isoformat(), "items": ledger}))
        self.account(passes[16])
        self.assertEqual(len(self.posted()), posts)
        self.assertEqual(len(self.business(day.isoformat())), 50)
        self.assertEqual(sum(1 for row in json.loads(ledger_path.read_text())["items"] if row["published_at"]), 50)


if __name__ == "__main__":
    unittest.main()
