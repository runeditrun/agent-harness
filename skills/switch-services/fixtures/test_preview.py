"""What a manager does with preview.py in one sitting, from fictional records only."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

COMMAND = Path(__file__).resolve().parents[1] / "preview.py"
DOCUMENT = {
    "schema": "rer-switch-preview/1", "key": "monitoring", "job": "Monitoring", "from": {"name": "Old Watch"},
    "to": {"name": "Watch", "product": "Uptime", "address": "https://watch.teapots.example/"},
    "now": "Old Watch checks the shop and mails the team.", "basis": "side_by_side",
    "period": {"from": "2026-11-01T00:00:00Z", "to": "2026-12-01T00:00:00Z"}, "ran_at": "2026-12-01T01:00:00Z", "cases": 3,
    "headline": "Of 3 outages, Watch would have caught 2.",
    "measures": [{"label": "Outages caught", "old": "3", "new": "2", "better": "old"}],
    "examples": [{"at": "2026-11-03T02:00:00Z", "title": "The shop was down", "old": "Mailed at 02:01", "new": None, "better": "old"}],
    "not_compared": ["Whether anyone read the mail."],
    "change": {"steps": ["Turn alerts on."], "steps_done": [True], "notices": "The team sees a new sender.", "sends": "Alerts to the team.", "minutes": 5},
    "needs": [], "back": {"steps": ["Turn alerts off."], "minutes": 5, "until": "2099-01-01T00:00:00Z"}, "url": None,
}


class OneSitting(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def run_with(self, *args, **files):
        for name, data in files.items():
            (self.folder / name).write_text(data if isinstance(data, str) else json.dumps(data))
        return subprocess.run([sys.executable, "-I", str(COMMAND), *args], cwd=self.folder, capture_output=True, text=True, timeout=60)

    def test_check_passes_a_whole_document_and_names_what_the_business_would_refuse(self):
        good = self.run_with("check", "good", good=DOCUMENT)
        self.assertEqual(good.returncode, 0, good.stdout + good.stderr)
        bad = self.run_with("check", "bad", bad={
            **DOCUMENT, "cases": "3", "extra": 1, "period": {"from": "2026-11-01", "to": "2026-12-01T00:00:00Z"},
            "job": "Mail to dana@teapots.example", "url": "https://elsewhere.example/cases",
            "examples": [{**DOCUMENT["examples"][0], "title": "dana@teapots.example wrote", "url": "https://watch.teapots.example/i/1"}]})
        self.assertEqual(bad.returncode, 1)
        for field in ("cases", "document.extra", "period.from", "examples[0]", "job", "url"):
            self.assertIn(f"fix: {field}", bad.stdout)
        self.assertNotIn("examples[0].url", bad.stdout)

    def test_pair_counts_both_ways_and_notices_a_list_in_another_zone(self):
        old = [{"at": "2026-11-03T02:00:00Z", "end": "2026-11-03T02:20:00Z", "what": "Shop"},
               {"at": "2026-11-09T10:00:00Z", "end": "2026-11-09T10:05:00Z", "what": "Shop"},
               {"at": 1795136400, "end": 1795137000, "what": "Checkout"}]
        new = "at,end,what\n2026-11-03 12:01,2026-11-03 12:20,shop\n2026-11-20 11:01,2026-11-20 11:10,Pay\n2026-11-25 09:00,,Shop\n"
        right = self.run_with("pair", "old", "new", "--new-zone", "Australia/Brisbane", "--same", "Checkout=Pay", "--out", "pairs", old=old, new=new)
        self.assertEqual(right.returncode, 0, right.stderr)
        pairs = json.loads((self.folder / "pairs").read_text())
        self.assertEqual([len(pairs[kind]) for kind in ("matched", "missed", "extra")], [2, 1, 1])
        self.assertEqual(pairs["missed"][0]["at"], "2026-11-09T10:00:00Z")
        self.assertNotIn("another zone", right.stdout)
        wrong = self.run_with("pair", "old", "new", "--new-zone", "UTC", "--same", "Checkout=Pay")
        self.assertIn("-10 hours", wrong.stdout)
        self.assertNotEqual(self.run_with("pair", "old", "new").returncode, 0)


if __name__ == "__main__":
    unittest.main()
