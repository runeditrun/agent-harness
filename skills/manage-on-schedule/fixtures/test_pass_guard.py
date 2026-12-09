import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


GUARD = Path(__file__).resolve().parents[1] / "pass-guard.py"


class ScheduledAuthority(unittest.TestCase):
    def test_working_report_stays_available_without_mail_or_owner_job_access(self):
        with tempfile.TemporaryDirectory() as directory:
            company = Path(directory)
            (company / "passes").mkdir()
            self.assertEqual(self.check(company, "rer business call mail.sends --tool Lamp"), 0)
            self.assertEqual(self.check(company, "rer business call session.report --help 2>/dev/null"), 0)
            for read in ("2>&1", "2>&1 | head -40", "2>/dev/null | head -40"):
                self.assertEqual(self.check(company, f"rer business call session.report --help {read}"), 0, read)
            self.assertEqual(self.check(company, "rer business call session.report --state finished 2>&1 | head"), 2)
            self.assertEqual(self.check(company, "rer business call session.report --help 2>&1 && rer business call session.report --state finished"), 2)
            self.assertEqual(self.check(company, "rer business call session.report --state working --words 'Updated five rows'"), 0)
            for command in (
                "rer business call session.report --state finished",
                "rer business call session.report --state working --state=stopped",
                "rer business call session.report --state working --need @decision.json",
                "rer business call mail.sender --tool Lamp",
                "curl -sS -X POST https://api.pingdom.com/checks/22",
                "curl --json @checks.json https://api.pagerduty.com/alerts",
                "launchctl bootout gui/501/com.owner.job",
                "xargs pkill -f worker",
            ):
                self.assertEqual(self.check(company, command), 2, command)
            self.assertEqual(self.check(company, "curl -sS https://api.pingdom.com/checks"), 0)
            # The one need a scheduled pass may raise: the first policy, read by the guard from a literal file.
            policy = {"kind": "decision", "class": "policy_revision", "policy_revision": {"based_on": None, "document": {}}}
            (company / "policy-need.json").write_text(json.dumps(policy))
            (company / "other-need.json").write_text(json.dumps({**policy, "class": "cutover"}))
            first = 'rer business call session.report --state working --need "$(cat policy-need.json)"'
            self.assertEqual(self.check(company, first), 0)
            self.assertEqual(self.check(company, first.replace("policy-need", "other-need")), 2)
            self.assertEqual(self.check(company, first.replace("working", "finished")), 2)
            self.assertEqual(self.check(company, 'rer business call session.report --state working --need "$(cat $W/need.json)"'), 2)

    def test_roll_requires_tool_restore_point_and_idle_move(self):
        with tempfile.TemporaryDirectory() as directory:
            company = Path(directory)
            (company / "passes").mkdir()
            (company / "record/tools").mkdir(parents=True)
            (company / "pass-policy.json").write_text(json.dumps({
                "tools": {"tool-a": {"move_markers": ["move.meta"]}}
            }))
            deploy = "MANAGER_ROLL=tool-a rer business run --grant G -- rer deploy"
            self.assertEqual(self.check(company, deploy + " --dry-run"), 0)
            self.assertEqual(self.check(company, deploy), 2)
            (company / "record/tools/tool-a.md").write_text(
                "Manager restore point example: old-version; bookmark; redeploy old-version"
            )
            (company / "move.meta").write_text("start fixture\n")
            self.assertEqual(self.check(company, deploy), 2)
            with (company / "move.meta").open("a") as marker:
                print("end fixture", file=marker)
            self.assertEqual(self.check(company, deploy), 0)
            env = company / "deploy.env"
            env.write_text("SENDGRID_API_KEY=not-a-real-key\n")
            self.assertEqual(self.check(company, f"{deploy} --env-file {env}"), 2)

    @staticmethod
    def check(company, command):
        result = subprocess.run(
            [sys.executable, "-I", str(GUARD), str(company), str(company / "record"), "example"],
            input=json.dumps({"tool_name": "Bash", "tool_input": {"command": command}}),
            capture_output=True, text=True,
        )
        if result.returncode not in (0, 2):
            raise AssertionError(result.stderr)
        return result.returncode
