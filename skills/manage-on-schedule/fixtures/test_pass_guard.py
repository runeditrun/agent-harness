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
                'node "$RER_STARTER_RER" business call session.report --session other --state stopped',
                "node /bin/rer.mjs business call 'session.report' --args-file report.json",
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

    def test_a_tool_gets_its_relay_sender_in_one_form_and_prose_is_not_mail(self):
        with tempfile.TemporaryDirectory() as directory:
            company = Path(directory)
            (company / "passes").mkdir()
            (company / "work/deploy/control/stump").mkdir(parents=True)
            sender = (f"rer business call mail.sender --tool Stump --address https://stump-x.runeditrun.workers.dev "
                      f"--env-file {company}/work/deploy/control/stump/mail.env")
            self.assertEqual(self.check(company, sender), 0)
            self.assertEqual(self.check(company, sender + " 2>&1 | tail -3"), 0)
            for command in (
                sender.replace("mail.sender", "mail.sender.revoke"),
                sender.replace("--tool Stump ", ""),
                sender + " --extra x",
                sender + f" > {company}/pass.env",
                sender.replace(str(company), "/tmp"),
                sender.replace(f"{company}/work/deploy/control/stump/mail.env", "$C/mail.env"),
                sender.replace("https://", "http://"),
                f"{sender}; rer business call mail.sender --tool Lamp",
                "echo done | mail owner@example.com",
                "xargs mail owner@example.com",
            ):
                self.assertEqual(self.check(company, command), 2, command)
            (company / "pass-policy.json").write_text(json.dumps({"mail_sender": False}))
            self.assertEqual(self.check(company, sender), 2)
            (company / "pass-policy.json").unlink()
            # Words in a record about mail, and a grep pattern that is not an address, are not a send.
            self.assertEqual(self.check(company, "grep -v -E 'https://[^ ]*(link)' log | head; echo 'Stump has no sign-in mail yet' >> work/note.md"), 0)

    def test_text_only_written_or_searched_passes_and_text_a_shell_runs_is_judged(self):
        with tempfile.TemporaryDirectory() as directory:
            company = Path(directory)
            (company / "passes").mkdir()
            (company / "record/tools").mkdir(parents=True)
            (company / "pass-policy.json").write_text(json.dumps({"tools": {"tool-a": {}}, "write_hosts": ["app.runeditrun.com"]}))
            prose = "it's one command:\nrer deploy\nrer business call session.report --state finished\nsendgrid\n"
            for command in (
                f"cat > record/tools/tool-a.md <<'EOF'\n{prose}EOF",
                "chk(){ curl -s https://tool.example/health | tr -d '\\n'; }; chk",
                "grep -rho 'rer business call session.report[^\"]*' passes/*.log | head -3",
                "echo 'run rer deploy after the sendgrid move' >> record/tools/tool-a.md",
            ):
                self.assertEqual(self.check(company, command), 0, command)
            for command in (
                f"bash <<'EOF'\n{prose}EOF",
                f"cat <<'EOF' | sh\n{prose}EOF",
                f"cat > x.sh <<'EOF'\n{prose}EOF\nbash x.sh",
                "cat > note.md <<EOF\n$(rer deploy)\nEOF",
                "echo 'rer deploy' | (bash)",
                "bash <<<'rer deploy'",
                "bash <<'EOF'\n# the company's step\nrer deploy\nEOF\necho 'done'",
                "sh -c 'rer deploy'",
                "cat >> note.md <<'EOF'\nthe company's own\nEOF\nrer deploy\necho 'done'",
            ):
                self.assertEqual(self.check(company, command), 2, command)

    def test_a_deploy_started_through_long_run_is_judged_as_the_deploy(self):
        with tempfile.TemporaryDirectory() as directory:
            company = Path(directory)
            (company / "passes").mkdir()
            (company / "record/tools").mkdir(parents=True)
            (company / "pass-policy.json").write_text(json.dumps({"tools": {"tool-a": {}}}))
            run = "python3 -I pack/skills/manage-on-schedule/long-run.py start d1 -- rer business run --grant G -- rer deploy"
            self.assertEqual(self.check(company, f"MANAGER_ROLL=tool-a {run} --dry-run"), 0)
            self.assertEqual(self.check(company, f"MANAGER_ROLL=tool-a {run}"), 2)
            self.assertEqual(self.check(company, run), 2)
            self.assertEqual(self.check(company, "python3 -I pack/skills/manage-on-schedule/long-run.py wait d1 500"), 0)
            (company / "record/tools/tool-a.md").write_text("Manager restore point example: none; none; remove it")
            self.assertEqual(self.check(company, f"MANAGER_ROLL=tool-a {run}"), 0)

    def test_public_hold_feed_reads_fail_closed_while_writes_stay_on_approved_hosts(self):
        with tempfile.TemporaryDirectory() as directory:
            company = Path(directory)
            (company / "passes").mkdir()
            (company / "pass-policy.json").write_text(json.dumps({"write_hosts": ["app.runeditrun.com"]}))
            feed = "https://runeditrun.com/data/seeds.json"
            for command in (f"curl -fsS --max-time 15 {feed} | jq '[.releaseHolds[]?|.repository]'",
                            f"curl -X GET -fsS {feed}", f"curl -ksS {feed}"):
                self.assertEqual(self.check(company, command), 0, command)
            for command in (f"curl -fsS -F file=@x {feed}", f"curl -fsSd a=1 {feed}", f"curl -fsS -T x {feed}",
                            f"curl -fsS -K cfg {feed}", f"curl -fsS --request post {feed}"):
                self.assertEqual(self.check(company, command), 2, command)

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
            need("another-tool", **{"class": "tool.switch"})
            self.assertEqual(self.check(company, report, cwd=company), 2, "a second switch before the first settles")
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

    def test_request_clarification_uses_the_same_holds_and_daily_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            company = Path(directory)
            (company / "passes").mkdir()
            ledger = company / "passes/today-asks.json"
            policy = company / "pass-policy.json"
            report = "rer business call session.report --session daily --state working --words Waiting --need @need.json"
            first = {"id": "room-a", "label": "Room A"}
            second = {"id": "room-b", "label": "Room B"}
            need = {"kind": "decision", "class": "request.clarification", "request_id": "3ba7136d-1080-43ea-83bf-3742fd41ad71",
                    "words": "Which room should I reserve?", "action": "Choose a room", "because": "Both rooms are free.",
                    "default": "Wait, because either room could work.", "options": [first, second]}

            def ask(card, code):
                (company / "need.json").write_text(json.dumps(card))
                self.assertEqual(self.check(company, report, cwd=company), code, card)

            binary = {k: v for k, v in need.items() if k != "options"}
            ask(binary, 2)
            for change in ({"class": "rooms"}, {"class": "cutover", "plan": {}}, {"kind": "payment"},
                           {"request_id": "room-1"}, {"words": ""}, {"page": "/rooms"}, {"plan": {}}, {"policy_revision": {}}):
                ask({**need, **change}, 2)
            rooms = [{"id": f"room-{i}", "label": f"Room {i}"} for i in range(7)]
            for options in (None, [first], [first, None], rooms):
                ask(dict(need, options=options), 2)
            for change in ({"id": "room-a"}, {"id": "Room B"}, {"action": "yes"}, {"label": " "}, {"label": "ROOM A!"},
                           {"label": "Decline"}, {"label": "Room\u200bB"}, {"label": "https://example.test/login?x=1"},
                           {"label": "x" * 101}):
                ask(dict(need, options=[first, {**second, **change}]), 2)
            for held in (need["class"], need["request_id"]):
                policy.write_text(json.dumps({"held_decisions": [held]}))
                ask(need, 2)
            policy.unlink()
            self.assertFalse(ledger.exists())
            ask(need, 0)
            self.assertEqual(list(json.loads(ledger.read_text())), ["request.clarification " + need["request_id"]])
            ask({**binary, "class": "rooms", "request_id": "one"}, 0)
            ask(dict(need, request_id="a018af45-39e1-4ec2-bfed-676343093bde", options=rooms[:6]), 0)
            ask(dict(need, request_id="9beb41ab-c71c-4cf1-a27a-86baaf874be8"), 2)
            ask(need, 0)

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

    @staticmethod
    def check(company, command, cwd=None):
        result = subprocess.run(
            [sys.executable, "-I", str(GUARD), str(company), str(company / "record"), "example"],
            input=json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, **({"cwd": str(cwd)} if cwd else {})}),
            capture_output=True, text=True,
        )
        if result.returncode not in (0, 2):
            raise AssertionError(result.stderr)
        return result.returncode
