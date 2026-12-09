import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SKILLS = Path(__file__).resolve().parents[2]
GUARD = SKILLS / "manage-on-schedule/pass-guard.py"


class PolicyDecision(unittest.TestCase):
    def test_held_proposal_then_asked_once_a_day(self):
        with tempfile.TemporaryDirectory() as directory:
            company = Path(directory)
            (company / "passes").mkdir()
            document = {"schema": "rer-agent-policy/1", "catalogue": "rer-agent-classes/1",
                        "rules": [{"id": "stop", "class": "*", "do": "blocked"}], "spend": {"none": True}}
            digest = hashlib.sha256(json.dumps(document, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            binding = dict(business_id="studio", owner_id="editor", based_on=None, document=document, document_sha256=digest)
            need = {"kind": "decision", "class": "policy_revision", "request_id": "studio-rules",
                    "words": "Adopt the studio rules?", "action": "Review", "because": "The owner decides.",
                    "default": "Yes, because the studio requested the change.", "policy_revision": binding}
            need_file = company / "need.json"
            need_file.write_text(json.dumps(need))
            command = "rer business call session.report --session daily --state working --words Prepared --need @need.json"
            event = {"tool_name": "exec_command", "tool_input": {"cmd": command, "workdir": directory}}

            def guard(code):
                result = subprocess.run([sys.executable, "-IB", str(GUARD), directory, directory, "daily"],
                                        input=json.dumps(event), text=True, capture_output=True)
                self.assertEqual(result.returncode, code, result.stderr)
                if code == 2:
                    self.assertIn('Manager scope:', result.stderr)

            settings = company / "pass-policy.json"
            settings.write_text(json.dumps({"held_decisions": [need["request_id"]]}))
            guard(2)
            self.assertFalse((company / "passes/today-asks.json").exists())
            settings.unlink()
            guard(0)
            guard(0)
            self.assertEqual(len(json.loads((company / "passes/today-asks.json").read_text())), 1)

