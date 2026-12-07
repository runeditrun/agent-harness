import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import unittest

HELPER = Path(__file__).resolve().parents[1] / "secret-to-file.py"

# A stand-in for `rer business call mail.sender --json`: the Business answer shape, a sentinel key from the test's
# environment, and the behaviours that would leak it (a progress line naming it, garbage output, a late failure).
FAKE_RER = r'''
import json, os, sys
from pathlib import Path
Path(os.environ["CALLED"]).write_text(" ".join(sys.argv[1:]))
key, mode = os.environ["SENTINEL"], os.environ.get("MODE", "issue")
if mode == "refuse":
    print(json.dumps({"status": "refused", "code": "business_computer_not_found", "message": "not connected"}))
    sys.stderr.write("Business refused: not connected\n")
    sys.exit(1)
if mode == "garbage":
    print("secret: MAIL_API_KEY=" + key)
    sys.exit(0)
sys.stderr.write("progress " + key + "\n")
print(json.dumps({"tool": "Uptime", "replaced": True, "settings": {"MAIL_PROVIDER": "rer", "MAIL_FROM": "Uptime <relay@mail.example.test>",
    "MAIL_RELAY_URL": "https://app.example.test/relay"}, "secret": {"MAIL_API_KEY": key}, "instruction": "Write " + key + " now"}))
sys.exit(3 if mode == "late-failure" else 0)
'''


class SecretToFile(unittest.TestCase):
    def setUp(self):
        self.directory = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-r", str(self.directory)]))
        (self.directory / "rer.py").write_text(FAKE_RER)
        self.sentinel = "sentinel-" + secrets.token_urlsafe(32)
        self.env_file = self.directory / "uptime.env"
        self.called = self.directory / "called"

    def run_helper(self, mode="issue"):
        env = {**os.environ, "SENTINEL": self.sentinel, "MODE": mode, "CALLED": str(self.called)}
        command = [sys.executable, "-I", str(HELPER), "--env-file", str(self.env_file), "--",
                   sys.executable, str(self.directory / "rer.py"), "business", "call", "mail.sender", "--tool", "Uptime"]
        done = subprocess.run(command, capture_output=True, text=True, env=env)
        self.assertNotIn(self.sentinel, done.stdout + done.stderr)
        return done

    def test_key_goes_only_to_the_private_env_file(self):
        self.env_file.write_text("OWNER_EMAIL=owner@example.test\nMAIL_FROM=old\n")
        self.env_file.chmod(0o600)
        done = self.run_helper()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("--json", self.called.read_text())
        self.assertIn("[credential]", done.stderr)
        answer = json.loads(done.stdout)
        self.assertTrue(answer["replaced"])
        self.assertEqual(answer["secret"], {"MAIL_API_KEY": f"[written to {self.env_file}]"})
        self.assertEqual(answer["settings"]["MAIL_PROVIDER"], "rer")
        self.assertEqual(self.env_file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.env_file.read_text().splitlines(), [
            "OWNER_EMAIL=owner@example.test", "MAIL_FROM=Uptime <relay@mail.example.test>", "MAIL_PROVIDER=rer",
            "MAIL_RELAY_URL=https://app.example.test/relay", f"MAIL_API_KEY={self.sentinel}"])

    def test_failures_never_show_the_key(self):
        self.env_file.write_text("")
        self.env_file.chmod(0o644)
        unsafe = self.run_helper()
        self.assertEqual(unsafe.returncode, 2)
        self.assertFalse(self.called.exists(), "an unsafe env file is refused before the key is replaced")
        self.env_file.unlink()

        refused = self.run_helper("refuse")
        self.assertEqual(refused.returncode, 1)
        self.assertEqual(json.loads(refused.stdout)["code"], "business_computer_not_found")
        self.assertFalse(self.env_file.exists())

        garbage = self.run_helper("garbage")
        self.assertEqual(garbage.returncode, 1)
        self.assertEqual(garbage.stdout, "")
        self.assertIn("run this again to replace it", garbage.stderr)

        late = self.run_helper("late-failure")
        self.assertEqual(late.returncode, 3)
        self.assertIn(f"MAIL_API_KEY={self.sentinel}", self.env_file.read_text())


if __name__ == "__main__":
    unittest.main()
