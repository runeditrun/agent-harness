"""Exercise the release-watch command with the Git, GitHub and paid model edges faked."""

import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit


FIXTURES = Path(__file__).resolve().parent
WATCH = FIXTURES.parent / "release-watch.py"
REPOSITORY = "publisher/tool"
TAG = "v1.2.0"
COMMIT = "a" * 40
TAG_OBJECT = "b" * 40
OTHER_COMMIT = "c" * 40


class ReleaseWatchTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(dir=FIXTURES)
        self.addCleanup(scratch.cleanup)
        self.company = Path(scratch.name)
        target = {"tool": "tool", "repository": REPOSITORY, "workflow": "verify.yml", "event": "push", "after": "v1.0.0"}
        (self.company / "release-watch.json").write_text(json.dumps([target]))
        self.model_log = self.company / "called"
        self.runner = self.company / "pack/skills/manage-on-schedule/run-pass.sh"
        self.runner.parent.mkdir(parents=True)
        self.set_runner()
        self.calls = []
        self.set_remote()

    def set_runner(self, status=0):
        self.runner.write_text(f'exit {status}\n' if status else 'printf "%s\\n" "$@" >> "$1/called"\n')

    def set_remote(self, latest=TAG, exact_sha=COMMIT, newer_pending=False):
        git = self.company / "git"
        pending = f"printf '%s\\t%s\\n' '{OTHER_COMMIT}' 'refs/tags/v1.3.0'" if newer_pending else ':'
        # A peeled annotated tag and a higher prerelease check both ordering and the exact commit.
        git.write_text(f"""#!/bin/sh
set -eu
test "${{GH_TOKEN:-}}${{GIT_CONFIG_COUNT:-}}" = ''
test "$HOME" = /var/empty
test "$5" = https://github.com/{REPOSITORY}.git
printf '%s\\t%s\\n' '{TAG_OBJECT}' 'refs/tags/{latest}'
if [ "$6" = 'v*' ]; then
  {pending}
  printf '%s\\t%s\\n' '{COMMIT}' 'refs/tags/{latest}^{{}}' '{OTHER_COMMIT}' 'refs/tags/v8.0.0-beta.1'
else
  printf '%s\\t%s\\n' '{exact_sha}' 'refs/tags/{latest}^{{}}'
fi
""")
        git.chmod(0o755)

    def run_watch(self, runs, newer_pending=False):
        def respond(request, timeout):
            self.calls.append(request.full_url)
            url = urlsplit(request.full_url)
            self.assertEqual(url.netloc, "api.github.com")
            self.assertEqual(url.path, f"/repos/{REPOSITORY}/actions/runs")
            sha = parse_qs(url.query)["head_sha"]
            self.assertIn(sha, [[COMMIT], [OTHER_COMMIT]] if newer_pending else [[COMMIT]])
            self.assertIsNone(request.get_header("Authorization"))
            found = runs if sha == [COMMIT] else []
            data = {"workflow_runs": found, "total_count": len(found)}
            return io.BytesIO(json.dumps(data).encode())

        args = [str(WATCH), str(self.company), "codex"]
        env = {"PATH": str(self.company) + os.pathsep + os.environ["PATH"], "GH_TOKEN": "fixture", "GIT_CONFIG_COUNT": "1"}
        with patch.dict(os.environ, env), patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()) as logs:
            with patch("urllib.request.OpenerDirector.open", side_effect=respond):
                original_umask = os.umask(0o077)
                try:
                    with self.assertRaises(SystemExit) as result:
                        runpy.run_path(str(WATCH), run_name="__main__")
                finally:
                    os.umask(original_umask)
        return result.exception.code, logs.getvalue()

    def verify(self, **overrides):
        return {
            "id": 121, "head_sha": COMMIT, "head_branch": TAG,
            "head_repository": {"full_name": REPOSITORY}, "path": ".github/workflows/verify.yml",
            "event": "push", "status": "completed", "conclusion": "success", **overrides,
        }

    def test_a_baseline_tag_uses_no_api_or_model(self):
        self.set_remote(latest="v1.0.0")
        self.assertEqual(self.run_watch([])[0], 0)
        self.assertFalse(self.calls)
        self.assertFalse(self.model_log.exists())

    def test_unverified_and_red_releases_do_not_wake_the_model(self):
        cases = [
            ([], 0, "pending publisher verify"),
            ([self.verify(head_branch="main")], 0, "pending publisher verify"),
            ([self.verify(head_repository={"full_name": "fork/tool"})], 0, "pending publisher verify"),
            ([self.verify(head_sha=TAG_OBJECT)], 1, "another commit"),
            ([self.verify(status="in_progress", conclusion=None)], 0, "pending workflow completion"),
            ([self.verify(), self.verify(id=122, conclusion="failure")], 0, "run 122 concluded failure"),
        ]
        for runs, status, message in cases:
            with self.subTest(runs=runs):
                code, output = self.run_watch(runs)
                self.assertEqual(code, status, output)
                self.assertIn(message, output)
                self.assertFalse(self.model_log.exists())

    def test_tag_moving_after_verification_does_not_wake_the_model(self):
        self.set_remote(exact_sha=OTHER_COMMIT)
        code, output = self.run_watch([self.verify()])
        self.assertEqual(code, 0, output)
        self.assertIn("moved or removed the tag", output)
        self.assertFalse(self.model_log.exists())

    def test_green_wake_retries_a_busy_pass_then_delivers_once(self):
        self.set_remote(newer_pending=True)
        code, output = self.run_watch([self.verify()], newer_pending=True)
        self.assertEqual(code, 0, output)
        self.assertIn("v1.3.0", output)
        self.assertIn(f"{TAG} delivered to the manager", output)

        (self.company / "passes/release-watch.json").unlink()
        self.model_log.unlink()
        self.calls.clear()
        self.set_remote()
        self.set_runner(status=75)
        code, output = self.run_watch([self.verify()])
        self.assertEqual(code, 0, output)
        self.assertIn("waiting for the running manager pass", output)
        self.assertFalse(self.model_log.exists())

        self.set_runner()
        code, output = self.run_watch([self.verify()])
        self.assertEqual(code, 0, output)
        self.assertIn("delivered to the manager", output)
        args = [str(self.company), "codex", "--user", "--release", "tool", REPOSITORY, TAG, COMMIT,
                f"https://github.com/{REPOSITORY}/actions/runs/121"]
        self.assertEqual(self.model_log.read_text().splitlines(), args)

        self.assertEqual(self.run_watch([])[0], 0)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.model_log.read_text().splitlines(), args)


if __name__ == "__main__":
    unittest.main()
