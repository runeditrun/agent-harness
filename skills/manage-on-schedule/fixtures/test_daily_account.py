"""A pass's daily account through run-pass.sh, with the model and the Business (rer) faked at their edges."""

import json
from pathlib import Path
import subprocess
import tempfile
import time
import unittest


RUN_PASS = Path(__file__).resolve().parent.parent / "run-pass.sh"

# The model: writes the account lines the test hands it for this pass, then exits with the test's status.
AGENT = """#!/bin/bash
pass_id=$(grep -o 'pass id [a-z]*-[0-9TZ]*' | head -1 | cut -d' ' -f3)
[ -f "$PWD/lines.json" ] && cp "$PWD/lines.json" "passes/$pass_id.account.json"
exit "$(cat "$PWD/agent-exit" 2>/dev/null || echo 0)"
"""
# Record even a refused attempt to contact the Business.
RER = """#!/bin/bash
echo attempt >> "$PWD/business-calls"
exit 9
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

    def run_pass(self, status=0):
        time.sleep(1.1)  # A new pass id each pass, as the lock makes certain in use.
        (self.company / "agent-exit").write_text(str(status))
        done = subprocess.run(["/bin/bash", str(RUN_PASS), str(self.company), "claude", "--user"],
                              env=self.env, capture_output=True, text=True, timeout=60)
        self.assertFalse((self.company / "passes/.lock").exists())
        return done.returncode

    def ledger(self):
        days = sorted((self.company / "passes/account").glob("????-??-??.json"))
        return json.loads(days[-1].read_text())

    def test_pass_lines_reach_the_account_once_and_private_lines_stay_out(self):
        self.lines([
            {"kind": "did", "words": "Rolled Uptime to 0.5.58 after its checks passed.", "evidence": "tools/uptime.md"},
            {"kind": "decision", "words": "Pingdom's nine checks wait on your policy answer; default yes."},
            {"kind": "outcome", "words": "Mailed the summary to someone@example.com."},
            {"kind": "outcome", "words": "Read https://status.example.com and it answered."},
        ])
        self.assertEqual(self.run_pass(status=3), 3, "the pass's own exit reaches the starter unchanged")
        first = self.ledger()
        items = first["items"]
        self.assertEqual([i["kind"] for i in items], ["evidence", "did", "decision"])
        self.assertRegex(items[0]["words"], r"^Manager pass at \d\d:\d\d UTC, woken by its schedule, stopped early with exit 3")
        self.assertEqual(items[1]["evidence"], "tools/uptime.md")
        self.assertNotIn("example.com", json.dumps(first))
        self.assertRegex(items[0]["pass"], r"^manager-\d{8}T\d{6}Z$")
        self.assertTrue(all(i["published_at"] is None for i in items))
        self.assertFalse((self.company / "business-calls").exists())
        refusals = (self.company / "passes/account/publish.log").read_text()
        self.assertIn('"refused": "words_contact"', refusals)
        self.assertIn('"refused": "words_link"', refusals)
        self.assertNotIn("example.com", refusals)

        # A later pass of the day writing the same lines adds only its own runner line.
        self.assertEqual(self.run_pass(), 0)
        again = self.ledger()["items"]
        self.assertEqual(again[:-1], items)
        self.assertEqual(again[-1]["kind"], "evidence")
        self.assertIsNone(again[-1]["published_at"])
        self.assertFalse((self.company / "business-calls").exists())

    def test_held_publisher_preserves_existing_acknowledgements_and_pending_lines(self):
        self.lines([{"kind": "did", "words": "Checked all five tools from outside."}])
        self.assertEqual(self.run_pass(), 0)
        folder = self.company / "passes/account"
        ledger = self.ledger()
        # Model an acknowledgement retained from the preceding caller.
        ledger["items"][0]["published_at"] = ledger["items"][0]["at"]
        (folder / (ledger["date"] + ".json")).write_text(json.dumps(ledger))

        self.assertEqual(self.run_pass(), 0)
        items = self.ledger()["items"]
        self.assertEqual(items[:-1], ledger["items"])
        self.assertIsNone(items[-1]["published_at"])
        self.assertFalse((self.company / "business-calls").exists())


if __name__ == "__main__":
    unittest.main()
