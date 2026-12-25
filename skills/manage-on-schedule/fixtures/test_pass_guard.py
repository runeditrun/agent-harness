import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


GUARD = Path(__file__).resolve().parents[1] / "pass-guard.py"


class Guard(unittest.TestCase):
    """The guard keeps secrets and other companies, Stop, the owner's own acts and the company's own file; everything else runs."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name).resolve()
        self.company = root / "acme"
        for folder in ("passes", "record", "work", "creds", "pack"):
            (self.company / folder).mkdir(parents=True)
        (self.company / "creds/store.env").write_text("KEY=value\n")
        (self.company / "pass-policy.json").write_text("{}")
        (self.company / ".rer-home/business/credentials").mkdir(parents=True)
        for company in (self.company, root / "login"):
            (company / ".rer-home/config/.wrangler/config").mkdir(parents=True)
        # The guard reads company/excluded-sources.json from the pack it runs from (pack -> .rer/agent-harness live), so it
        # runs here from a pack inside the company with a company file of its own, the same at every site.
        self.guard = self.company / "pack/skills/manage-on-schedule/pass-guard.py"
        self.guard.parent.mkdir(parents=True)
        shutil.copy(GUARD, self.guard)
        (self.company / "pack/company").mkdir()
        (self.company / "pack/company/excluded-sources.json").write_text(json.dumps(
            {"hosts": ["status.example"], "literals": ["checks.example/api/1234"], "relay_keys": ["oldhelp"],
             "relay_paths": ["/retired/"]}))
        (root / "other").mkdir()
        (root / "other/handover.json").write_text("{}")
        (root / "desktop/.rer-home/business").mkdir(parents=True)

    def tearDown(self):
        self.directory.cleanup()

    def run_guard(self, tool, payload, session="manager-example", cwd=None, sealed=False):
        event = {"tool_name": tool, "tool_input": payload, "cwd": str(cwd or self.company)}
        env = {k: v for k, v in os.environ.items() if not k.startswith(("ORCH_CREDS", "RER_BUSINESS_CREDENTIAL", "STARTER_SEALED"))}
        if sealed:
            env["STARTER_SEALED"] = "1"
        done = subprocess.run([sys.executable, "-I", str(self.guard), str(self.company), str(self.company / "record"), session],
                              input=json.dumps(event), capture_output=True, text=True, timeout=10, env=env)
        self.assertIn(done.returncode, (0, 2), done.stderr)
        return done.returncode, done.stderr

    def bash(self, command, session="manager-example"):
        return self.run_guard("Bash", {"command": command}, session)

    def test_ordinary_work_runs(self):
        # A manager's first acts, and the work it does every day.
        for command in (
            "rer business call read_handover --json > /tmp/gm-handover.json; head -c 6000 /tmp/gm-handover.json",
            "cat pass-policy.json; ls pack pack/skills; cat pack/skills/set-up/SKILL.md",
            "cat > work/gm/tools.json <<'EOF'\n{\"tools\":[]}\nEOF\nrer business call session.report --session m --state working "
            "--words \"Sorry for the wait: drafts sent\" --args-file work/gm/tools.json",
            "python3 -I pack/skills/manage-on-schedule/door-call.py happytohelp call happytohelp.conversations.reply "
            "--scopes happytohelp.conversations.reply --args-file work/rd/reply.json",
            "curl -sS -X POST https://support.acme.example/mcp --data @work/body.json",
            "rer business run --grant g1 -- wrangler secret put API_TOKEN < work/tool/token.txt",
            "git -C record add company.md && git -C record commit -m 'Week' && rm -f /tmp/x.json",
            # Prose naming `at` or `kill` inside quotes is not a command.
            "sed -i '' -e 's/as running (at v0.4.93)/as running (at v0.4.94)/' work/tools.md",
            "rer business call session.report --session m --state working --words 'Stopped (kill not needed); at 5pm'",
            # After git, either cd might fail. The guard tries this long argument from the company's parent too.
            "git status\ncd work\ncd ..\nprintf '%s' '" + "a short note " * 25 + "/end'",
            # A relay key names a relay source, not the company's own work folder of that name.
            "ls work/oldhelp && grep -rnE 'work/oldhelp/|inbox' work/oldhelp/ | head",
            f"cat {self.company}/work/oldhelp/README.md",
            "ls .rer-home/business; PATH=$PWD/.rer-home/bin:$PATH rer --version",
            "cd work && rer cloudflare && rer deploy --environment production", "rer cloudflare --login --device",
            "ssh -i ~/.ssh/deploy host.acme.example uptime",
        ):
            self.assertEqual(self.bash(command)[0], 0, command)
        self.assertEqual(self.run_guard("Read", {"file_path": str(Path.home() / ".claude/projects/x/tool-results/a.txt")})[0], 0)
        self.assertEqual(self.run_guard("Write", {"file_path": str(self.company / "record/week.md"), "content": "x"})[0], 0)

    def test_secrets_stay_in_the_key_store_and_other_companies_stay_theirs(self):
        self.assertEqual(self.bash("ls -R passes work creds; find . -not -path './creds/*' -name '*.json'")[0], 0)
        for command in ("cat creds/store.env", "find creds -exec cat {} +", f"grep KEY {self.company}/creds/store.env",
                        "cat ~/.env", f"cat {self.company.parent}/other/handover.json",
                        f"cat {self.company.parent}/desktop/record/company.md",
                        "cat .rer-home/business/credentials/*", "cat .rer-home/config/.wrangler/config/default.toml",
                        "cd .rer-home/config/.wrangler/config && cat default.toml",
                        f"cat {self.company.parent}/login/.rer-home/config/.wrangler/config/default.toml", "cp -r .rer-home/business work/", "cat ~/.ssh/deploy",
                        "security find-generic-password -w -s acme"):
            code, words = self.bash(command)
            self.assertEqual(code, 2, command)
            self.assertRegex(words, r"use a key through|work from this company's", command)
        self.assertEqual(self.run_guard("Read", {"file_path": str(self.company / "creds/store.env")})[0], 2)

    def test_the_runners_files_stay_the_runners_and_the_record_is_the_managers(self):
        for command in ("echo '{}' > pass-policy.json", "rm -rf pack/skills", "rmdir passes/.lock", "rm -rf .rer .rer-home"):
            code, words = self.bash(command)
            self.assertEqual(code, 2, command)
            self.assertIn("write your notes in the record", words, command)
        self.assertEqual(self.run_guard("Edit", {"file_path": str(self.company / "pack/AGENTS.md")})[0], 2)
        # The manager's own skills, tools, numbers and next session are its to write.
        for command in ("mkdir -p record/skills/refunds && printf 'description: refunds\\n' > record/skills/refunds/SKILL.md",
                        "echo 2026-12-20T09:00:00Z > record/next-session", "sed -i '' s/a/b/ record/numbers.md"):
            self.assertEqual(self.bash(command)[0], 0, command)

    def test_under_the_seal_the_seal_keeps_the_pack(self):
        # A session's shell was left in pack/ and the next command cd's back before writing.
        command = (f"cd {self.company} && W=work/m; python3 -I pack/skills/manage-on-schedule/door-call.py happytohelp "
                   "call happytohelp.articles.list --scopes happytohelp.articles.list > $W/articles.json 2>&1")
        self.assertEqual(self.run_guard("Bash", {"command": command}, cwd=self.company / "pack", sealed=True)[0], 0)
        self.assertEqual(self.run_guard("Bash", {"command": command}, cwd=self.company / "pack")[0], 0)
        self.assertEqual(self.run_guard("Bash", {"command": f"cd {self.company}; cd pack && echo x > AGENTS.md"}, sealed=True)[0], 0)
        self.assertEqual(self.run_guard("Bash", {"command": f"cd {self.company}; cd pack && echo x > AGENTS.md"})[0], 2)
        for command in ("echo '{}' > pass-policy.json", "rmdir passes/.lock", "cat creds/store.env"):
            self.assertEqual(self.run_guard("Bash", {"command": command}, sealed=True)[0], 2, command)

    def test_nothing_escapes_stop(self):
        for command in ("launchctl bootout gui/501/com.owner.job", "crontab -l | crontab -", "xargs pkill -f starter",
                        "setsid nohup node loop.mjs &", "kill -- -1", f"kill {os.getpid()}", "kill -9 4242",
                        "kill $(pgrep -f starter)"):
            code, words = self.bash(command)
            self.assertEqual(code, 2, command)
            self.assertIn("Stop can end it", words)

    def test_the_owners_own_acts_wait_for_them(self):
        for command in ("npx wrangler login", "gh auth login", "rer business call billing.pay --args-file work/p.json", "rer business disconnect",
                        "rer business run --grant g1 -- curl -X POST https://api.cloudflare.com/client/v4/user/tokens -d @work/t.json",
                        "curl https://api.stripe.com/v1/payment_intents -d amount=4900"):
            code, words = self.bash(command)
            self.assertEqual(code, 2, command)
            self.assertIn("ask them for that one act", words, command)

    def test_what_the_company_keeps_off_limits_is_not_reached(self):
        # pack/company/excluded-sources.json, the company file setUp writes.
        for command in ("curl -sS https://status.example/api/v1/pages", "curl https://checks.example/api/1234",
                        "sendmail owner@example.com < work/note.txt", "python3 -c 'import smtplib'",
                        "curl -X POST https://api.sendgrid.com/v3/mail/send -d @work/m.json",
                        "rer business call read_relay --key oldhelp", "rer business call read_relay --path /retired/x",
                        "curl -sS https://relay.example/oldhelp/x", "cat work/retired/x.md"):
            code, words = self.bash(command)
            self.assertEqual(code, 2, command)
            self.assertRegex(words, r"its replacement|through the company's tool", command)
        # Outside its own work/ a path naming a relay key stays refused: another company's folder, a repository name.
        for command in (f"ls {self.company.parent}/other/work/oldhelp", "gh repo clone example/oldhelp work/h"):
            code, words = self.bash(command)
            self.assertEqual(code, 2, command)
            self.assertIn("work/oldhelp/", words, command)
        self.assertEqual(self.run_guard("Bash", {"command": "gh repo clone example/oldhelp"}, cwd=self.company / "work")[0], 2)


if __name__ == "__main__":
    unittest.main()
