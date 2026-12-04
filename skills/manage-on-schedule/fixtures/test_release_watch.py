"""Exercise the release-watch command with the Git, GitHub and paid model edges faked."""

import contextlib
from datetime import datetime, timedelta, timezone
from email.message import Message
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit


FIXTURES = Path(__file__).resolve().parent
WATCH = FIXTURES.parent / "release-watch.py"
REPOSITORY = "publisher/tool"
TAG = "v1.2.0"
COMMIT = "a" * 40
TAG_OBJECT = "b" * 40
OTHER_COMMIT = "c" * 40
CLEAR_AT = datetime(2033, 6, 1, 12, tzinfo=timezone.utc)
BEFORE_CLEAR = CLEAR_AT - timedelta(minutes=1)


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

    def run_watch(self, runs, newer_pending=False, *, status=200, headers=None, total=None, error_message=b"",
                  command=("codex",), now=None):
        def respond(request, timeout):
            self.calls.append(request)
            url = urlsplit(request.full_url)
            self.assertEqual(url.netloc, "api.github.com")
            self.assertEqual(url.path, f"/repos/{REPOSITORY}/actions/runs")
            sha = parse_qs(url.query)["head_sha"]
            self.assertIn(sha, [[COMMIT], [OTHER_COMMIT]] if newer_pending else [[COMMIT]])
            self.assertIsNone(request.get_header("Authorization"))
            response_headers = Message()
            for key, value in (headers or {}).items():
                response_headers[key] = value
            if status != 200:
                raise HTTPError(request.full_url, status, "fixture", response_headers, io.BytesIO(error_message))
            found = runs if sha == [COMMIT] else []
            data = {"workflow_runs": found, "total_count": len(found) if total is None else total}
            response = io.BytesIO(json.dumps(data).encode())
            response.headers = response_headers
            return response

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                if tz is None:
                    return now.astimezone().replace(tzinfo=None)
                return now.astimezone(tz)

        args = [str(WATCH), str(self.company), *command]
        env = {"PATH": str(self.company) + os.pathsep + os.environ["PATH"], "GH_TOKEN": "fixture", "GIT_CONFIG_COUNT": "1"}
        clock = patch("datetime.datetime", Clock) if now is not None else contextlib.nullcontext()
        with patch.dict(os.environ, env), patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()) as logs:
            with clock, patch("urllib.request.OpenerDirector.open", side_effect=respond):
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

    def hold_delivered_release(self):
        code, output = self.run_watch([self.verify()], now=BEFORE_CLEAR)
        self.assertEqual(code, 0, output)
        self.assertTrue(self.model_log.exists())
        state = self.company / "passes/release-watch.json"
        checkpoint = state.read_bytes()
        command = ("--hold-release", "tool", TAG, COMMIT, CLEAR_AT.strftime("%Y-%m-%dT%H:%M:%SZ"))
        code, output = self.run_watch([], command=command, now=BEFORE_CLEAR)
        self.assertEqual(code, 0, output)
        self.assertEqual(state.read_bytes(), checkpoint)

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

    def test_github_rate_limit_ends_the_tick_and_retries_on_the_next(self):
        self.set_remote(newer_pending=True)
        reset = "2033-05-18T03:33:20Z"
        cases = [
            (403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "2000000000"}, b"", reset),
            (403, {}, b' {"message":"You have exceeded a secondary rate limit."}', None),
            (429, {"Retry-After": "120"}, b"", None),
        ]
        for status, headers, error_message, reset_at in cases:
            with self.subTest(status=status):
                self.calls.clear()
                code, output = self.run_watch([], newer_pending=True, status=status, headers=headers,
                                              error_message=error_message)
                self.assertEqual(code, 0, output)
                self.assertRegex(output, r"waiting for GitHub rate limit reset at \d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
                if reset_at:
                    self.assertIn(reset_at, output.partition("reset at ")[2])
                self.assertEqual(len(self.calls), 1)
                self.assertFalse(self.model_log.exists())

        code, output = self.run_watch([self.verify()], newer_pending=True)
        self.assertEqual(code, 0, output)
        self.assertTrue(self.model_log.exists())

    def test_a_github_forbidden_response_without_rate_limit_evidence_fails(self):
        code, output = self.run_watch([], status=403)
        self.assertEqual(code, 1, output)
        self.assertIn("HTTP Error 403", output)
        self.assertFalse(self.model_log.exists())

    def test_incomplete_listing_stops_after_one_api_call(self):
        first_page = [self.verify(id=number) for number in range(1, 101)]
        code, output = self.run_watch(first_page, total=len(first_page) + 1, headers={"ETag": '"partial"'})
        self.assertEqual(code, 1, output)
        self.assertIn("run listing was incomplete", output)
        self.assertEqual(len(self.calls), 1)
        self.assertFalse(self.model_log.exists())

        code, output = self.run_watch([], status=304)
        self.assertEqual(code, 1, output)
        self.assertIsNone(self.calls[-1].get_header("If-none-match"))
        self.assertFalse(self.model_log.exists())

    def test_not_modified_listing_can_deliver_after_a_busy_pass(self):
        self.set_runner(status=75)
        etag = 'W/"verified-runs"'
        code, output = self.run_watch([self.verify()], headers={"ETag": etag})
        self.assertEqual(code, 0, output)
        self.assertFalse(self.model_log.exists())

        self.set_runner()
        code, output = self.run_watch([], status=304)
        self.assertEqual(code, 0, output)
        self.assertEqual(self.calls[-1].get_header("If-none-match"), etag)
        self.assertTrue(self.model_log.exists())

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

    def test_a_held_release_wakes_after_clear_then_a_final_outcome_stops_replay(self):
        self.hold_delivered_release()
        state = self.company / "passes/release-watch.json"
        checkpoint = state.read_bytes()
        first_pass = self.model_log.read_text().splitlines()

        self.calls.clear()
        code, output = self.run_watch([], now=BEFORE_CLEAR)
        self.assertEqual(code, 0, output)
        self.assertFalse(self.calls)
        self.assertEqual(self.model_log.read_text().splitlines(), first_pass)
        self.assertEqual(state.read_bytes(), checkpoint)

        code, output = self.run_watch([], now=CLEAR_AT, status=429, headers={"Retry-After": "120"})
        self.assertEqual(code, 0, output)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.model_log.read_text().splitlines(), first_pass)

        after_reset = CLEAR_AT + timedelta(minutes=3)
        verified = self.verify(id=123)
        self.set_remote(newer_pending=True)
        code, output = self.run_watch([verified], newer_pending=True, now=after_reset)
        self.assertEqual(code, 0, output)
        replay = first_pass[:-1] + [f"https://github.com/{REPOSITORY}/actions/runs/{verified['id']}"]
        self.assertEqual(self.model_log.read_text().splitlines(), first_pass + replay)
        self.assertEqual(state.read_bytes(), checkpoint)

        code, output = self.run_watch([], command=("--finish-release", "tool", TAG, COMMIT), now=after_reset)
        self.assertEqual(code, 0, output)
        self.calls.clear()
        code, output = self.run_watch([], newer_pending=True, now=after_reset + timedelta(minutes=1))
        self.assertEqual(code, 0, output)
        self.assertEqual([parse_qs(urlsplit(call.full_url).query)["head_sha"] for call in self.calls], [[OTHER_COMMIT]])
        self.assertEqual(self.model_log.read_text().splitlines(), first_pass + replay)
        self.assertEqual(state.read_bytes(), checkpoint)

    def test_a_tag_that_moves_during_held_release_verification_does_not_wake(self):
        self.hold_delivered_release()
        first_pass = self.model_log.read_text()
        self.set_remote(exact_sha=OTHER_COMMIT)

        code, output = self.run_watch([self.verify()], now=CLEAR_AT)

        self.assertEqual(code, 0, output)
        self.assertEqual(self.model_log.read_text(), first_pass)

    def test_runner_skips_a_release_settled_by_another_pass(self):
        model = self.company / "codex"
        model.write_text('#!/bin/sh\ncat > "$PWD/called"\n')
        model.chmod(0o755)
        env = dict(os.environ, PATH=str(self.company) + os.pathsep + os.environ["PATH"], RER_STARTER_SETTINGS="")
        args = ["/bin/bash", str(WATCH.with_name("run-pass.sh")), str(self.company), "codex", "--user",
                "--release", "tool", REPOSITORY, TAG, COMMIT, f"https://github.com/{REPOSITORY}/actions/runs/121"]

        config = self.company / "release-watch.json"
        watched_targets = config.read_bytes()
        config.unlink()
        subprocess.run(args, env=env, check=True)  # A hosted wake can call the runner without the watcher.
        self.assertTrue(self.model_log.read_text())
        self.model_log.unlink()

        config.write_bytes(watched_targets)
        code, output = self.run_watch([], command=("--finish-release", "tool", TAG, COMMIT))
        self.assertEqual(code, 0, output)
        result = subprocess.run(args, env=env, capture_output=True)
        self.assertEqual(result.returncode, 77, result.stderr)
        self.assertFalse(self.model_log.exists())


if __name__ == "__main__":
    unittest.main()
