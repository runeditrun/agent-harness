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
            self.assertEqual(self.check(company, "rer business call session.report --help 2>&1 | head -40"), 0)
            self.assertEqual(self.check(company, "rer business call session.report --state working --words 'Updated five rows'"), 0)
            for command in (
                "rer business call session.report --state finished",
                "rer business call session.report --state working --state=stopped",
                "rer business call session.report --state working --sign-in @link.json",
                "rer business call mail.sender --tool Lamp",
                "curl -sS -X POST https://api.pingdom.com/checks/22",
                "curl --json @checks.json https://api.pagerduty.com/alerts",
                "launchctl bootout gui/501/com.owner.job",
                "xargs pkill -f worker",
            ):
                self.assertEqual(self.check(company, command), 2, command)
            self.assertEqual(self.check(company, "curl -sS https://api.pingdom.com/checks"), 0)

    def test_scheduled_report_asks_only_today_decisions_three_new_a_day(self):
        with tempfile.TemporaryDirectory() as directory:
            company = Path(directory)
            (company / "passes").mkdir()
            report = "rer business call session.report --state working --words 'Asked one decision' --need @need.json"
            def need(request_id, **extra):
                (company / "need.json").write_text(json.dumps({
                    "kind": "decision", "class": "profile.timezone", "request_id": request_id, "words": "Use Brisbane time",
                    "action": "Set the time zone", "because": "It moves the day's boundary", "default": "Yes, because the team is there",
                    **extra}))
            need("tz-1")
            self.assertEqual(self.check(company, report, cwd=company), 0)
            self.assertEqual(self.check(company, report, cwd=company), 0, "re-reporting the same proposal is not a new ask")
            need("tz-2", plan={})
            self.assertEqual(self.check(company, report, cwd=company), 2)
            need("cutover-move", **{"class": "cutover", "plan": {"hostname": "status.example.test"}})
            self.assertEqual(self.check(company, report, cwd=company), 0)
            need("tz-3")
            self.assertEqual(self.check(company, report, cwd=company), 0)
            need("tz-4")
            self.assertEqual(self.check(company, report, cwd=company), 2, "a fourth new decision in one day")
            need("tz-1")
            self.assertEqual(self.check(company, report, cwd=company), 0)
            (company / "need.json").write_text(json.dumps({"kind": "payment", "words": "Pay", "action": "Pay", "page": "/business/x/billing"}))
            self.assertEqual(self.check(company, report, cwd=company), 2, "a legacy need")
            need("tz-1", page="/business/x/settings")
            self.assertEqual(self.check(company, report, cwd=company), 2, "an unknown field")
            self.assertEqual(self.check(company, "rm passes/today-asks.json", cwd=company), 2)

    def test_company_hold_refuses_held_decision_and_keeps_others(self):
        with tempfile.TemporaryDirectory() as directory:
            company = Path(directory)
            (company / "passes").mkdir()
            (company / "pass-policy.json").write_text(json.dumps({"held_decisions": ["policy.moves", "tz-held"]}))
            report = "rer business call session.report --state working --words 'Asked one decision' --need @need.json"
            for case, (cls, request_id, code) in {"held class": ("policy.moves", "moves-1", 2),
                                                  "held request": ("profile.timezone", "tz-held", 2),
                                                  "other decision": ("profile.timezone", "tz-1", 0)}.items():
                (company / "need.json").write_text(json.dumps({
                    "kind": "decision", "class": cls, "request_id": request_id, "words": "Use Brisbane time",
                    "action": "Set the time zone", "because": "It moves the day's boundary", "default": "Yes"}))
                self.assertEqual(self.check(company, report, cwd=company), code, case)
            self.assertEqual(list(json.loads((company / "passes/today-asks.json").read_text())), ["profile.timezone tz-1"],
                             "a held decision takes no place in the day's quota")
            self.assertEqual(self.check(company, "rer business call session.report --state working --words 'Checked'"), 0)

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

    def test_publisher_packet_required_before_migration_and_deployment(self):
        with tempfile.TemporaryDirectory() as directory:
            company = Path(directory)
            (company / "passes").mkdir()
            (company / "record/tools").mkdir(parents=True)
            commit = "a" * 40
            (company / "pass-policy.json").write_text(json.dumps({
                "tools": {"sample": {"publisher_putback": "verify.py"}}
            }))
            book = company / "record/tools/sample.md"
            book.write_text(f"Manager restore point example: v1.2.3 {commit}; bookmark; redeploy old worker")
            deploy = "MANAGER_ROLL=sample rer deploy"
            migrate = "MANAGER_ROLL=sample pnpm exec wrangler d1 migrations apply sample --remote"
            self.assertEqual(self.check(company, deploy), 2)
            # A company's private verifier owns its archive format and expected publisher digest.
            import hashlib
            expected = hashlib.sha256(b"released packet").hexdigest()
            (company / "verify.py").write_text(
                "import hashlib, sys\nfrom pathlib import Path\n"
                f"if sys.argv[1:] != ['sample', '1.2.3', {commit!r}]: sys.exit(1)\n"
                f"sys.exit(hashlib.sha256(Path(__file__).with_name('packet').read_bytes()).hexdigest() != {expected!r})\n"
            )
            for command in (migrate, deploy):
                (company / "packet").unlink(missing_ok=True)
                self.assertEqual(self.check(company, command), 2)
                (company / "packet").write_bytes(b"different packet")
                self.assertEqual(self.check(company, command), 2)
                (company / "packet").write_bytes(b"released packet")
                self.assertEqual(self.check(company, command), 0)
            book.write_text(f"Manager restore point example: v1.2.2 {commit}; bookmark; previous build")
            self.assertEqual(self.check(company, deploy), 2)

    def test_the_publisher_registry_handoffs_and_anchors_are_closed_to_the_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            company = Path(directory).resolve()
            (company / "passes").mkdir()
            keep = company / ".rer/publisher-putbacks"
            keep.mkdir(parents=True)
            registry = keep / "publisher-packets.json"
            (company / "pass-policy.json").write_text(json.dumps({
                "protected_paths": [str(keep)], "publisher_handoffs": "drop", "publisher_anchors": "keys/publisher.json"}))
            for command in (f"cp /tmp/forged.json {registry}", f"echo {{}} > {registry}",
                            f"mv {keep}/history/x.json {registry}", f"tee {keep}/work/put-back/uptime/0.5.59.tar.gz",
                            "cp /tmp/packet.tar.gz drop/uptime/0.5.59.tar.gz", "echo {} > keys/publisher.json"):
                self.assertEqual(self.check(company, command, cwd=company), 2, command)
            self.assertEqual(self.check(company, "", cwd=company, tool="Write",
                                        tool_input={"file_path": str(registry), "content": "{}"}), 2)
            self.assertEqual(self.check(company, "", cwd=company, tool="Edit",
                                        tool_input={"file_path": ".rer/publisher-putbacks/publisher-packets.json"}), 2)
            take = "python3 -I pack/skills/manage-on-schedule/release-watch.py . --finish-release uptime v0.5.59 " + "9" * 40 + " --taken"
            self.assertEqual(self.check(company, take, cwd=company), 0)

    @staticmethod
    def check(company, command, cwd=None, tool="Bash", tool_input=None):
        result = subprocess.run(
            [sys.executable, "-I", str(GUARD), str(company), str(company / "record"), "example"],
            input=json.dumps({"tool_name": tool, "tool_input": tool_input or {"command": command}, **({"cwd": str(cwd)} if cwd else {})}),
            capture_output=True, text=True,
        )
        if result.returncode not in (0, 2):
            raise AssertionError(result.stderr)
        return result.returncode
