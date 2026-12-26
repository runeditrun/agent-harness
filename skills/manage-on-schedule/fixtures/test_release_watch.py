"""Check that only the publisher's signed release proof wakes the manager, through the release watcher command."""

from datetime import datetime, timedelta, timezone
import fcntl
import json
import os
import socketserver
import subprocess
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from release_watch_fixture import (
    COMMIT, ENVELOPE, NEWER_RUN, NEWER_TAG, OLDER_RUN, OLDER_TAG, OTHER_COMMIT,
    OTHER_TAG_OBJECT, PACKAGE_RUN, REPOSITORY, SITE, TAG, UNRELATED_RUN, VERIFY_RUN, WATCH, WatchCompany,
)

CLEAR_AT = datetime(2033, 6, 1, 12, tzinfo=timezone.utc)
BEFORE_CLEAR = CLEAR_AT - timedelta(minutes=1)


class ReleaseWatchTest(WatchCompany):
    def test_desktop_daily_uses_current_installs_and_public_signatures(self):
        (self.company / "pass-policy.json").unlink()
        (self.company / "release-watch.json").unlink()
        choice = {"listing": "tool", "repository": f"https://github.com/{REPOSITORY}", "version": "9.0.0"}
        app = {"listing": "tool", "version": "v1.10.0", "open": True}
        replies = {"read_handover": {"stopped": False, "catalogue": "fresh", "wanted": [choice]},
                   "installations.list": {"apps": [app, {"reported": {**app, "version": "1.1.0"}}]}}

        def desktop(*command):
            edge = WATCH.with_name("fixtures") / "release-business.mjs"
            with patch.dict(os.environ, RER_DESKTOP_AGENT="1", NODE_OPTIONS="--import=" + edge.as_uri(),
                            WATCH_FOLDER=str(self.company), WATCH_REPLIES=json.dumps(replies)):
                return self.run_watch(self.verify(), command=command)

        code, output = desktop("--daily-intake")
        self.assertEqual(code, 0)
        self.assertEqual(output.split()[:4], ["tool", REPOSITORY, TAG, COMMIT])
        self.notices[TAG] = self.assets["untrusted"]
        self.assertEqual(desktop("--daily-intake"), (0, ""))
        self.assertEqual(self.requested_runs(), [VERIFY_RUN["runId"]])
        self.notice_calls.clear()
        replies["installations.list"]["apps"] = [app]
        self.assertEqual(desktop("--daily-intake"), (0, ""))
        replies["installations.list"]["apps"] = []
        self.assertEqual(desktop("--daily-intake"), (0, ""))
        self.assertFalse(self.notice_calls or self.model_log.exists())

        # The manager reported the installed version before recording its decision.
        replies["installations.list"]["apps"] = [{**app, "version": TAG}]
        self.assertEqual(desktop("--finish-release", "tool", "fork/tool", TAG, COMMIT)[0], 1)
        self.assertEqual(desktop("--finish-release", "tool", REPOSITORY, TAG, COMMIT)[0], 1)
        self.notices[TAG] = self.assets["verified"]
        self.assertEqual(desktop("--finish-release", "tool", REPOSITORY, TAG, OTHER_COMMIT)[0], 1)
        self.assertFalse((self.company / "passes/release-dispositions.json").exists())
        self.assertEqual(desktop("--finish-release", "tool", REPOSITORY, TAG, COMMIT)[0], 0)

    def test_host_reader_checks_the_same_signed_release_and_fails_closed(self):
        requests = []
        _, run = self.verify()
        replies = {
            f"/repos/{REPOSITORY}/releases/tags/{TAG}": {
                "status": 200, "value": {"tag_name": TAG, "draft": False, "prerelease": False},
            },
            f"/repos/{REPOSITORY}/actions/runs/{VERIFY_RUN['runId']}": {"status": 200, "value": run},
        }

        class Host(socketserver.StreamRequestHandler):
            def handle(self):
                path = self.rfile.readline().decode().strip()
                requests.append(path)
                self.wfile.write(json.dumps(replies[path]).encode() + b"\n")

        # Keep the Unix socket within macOS's path limit.
        with tempfile.TemporaryDirectory(dir="/tmp") as scratch:
            path = f"{scratch}/reader"
            (self.company / "launch").mkdir()
            (self.company / "launch/release-metadata-socket").write_text(path)
            with socketserver.UnixStreamServer(path, Host) as server:
                worker = Thread(target=server.serve_forever, daemon=True)
                worker.start()
                try:
                    command = ("--verify-release", REPOSITORY, TAG)
                    self.assertEqual(self.run_watch(status=429, command=command)[0], 0)
                    run["conclusion"] = "failure"
                    self.assertEqual(self.run_watch(status=429, command=command)[0], 1)
                    self.assertEqual(requests, list(replies) * 2)
                finally:
                    server.shutdown()
                    worker.join()
            self.assertEqual(self.run_watch(status=429, command=command)[0], 1)
        self.assertFalse(self.notice_calls)
        self.assertFalse(self.calls)

    def test_a_baseline_tag_uses_no_api_or_model(self):
        self.set_remote(latest="v1.0.0")
        self.assertEqual(self.run_watch()[0], 0)
        self.assertFalse(self.notice_calls)
        self.assertFalse(self.calls)
        self.assertFalse(self.model_log.exists())

    def test_release_without_trusted_declared_proof_uses_no_github_runs(self):
        cases = {
            "missing release": {},
            "missing signature": {TAG: {SITE: self.assets["verified"][SITE]}},
            "substituted declaration": {TAG: {ENVELOPE: self.assets["verified"][ENVELOPE],
                                              SITE: self.assets["multiple"][SITE]}},
            "untrusted signature": {TAG: self.assets["untrusted"]},
            "missing workflow declaration": {TAG: self.assets["no_workflow"]},
        }
        for problem, notices in cases.items():
            with self.subTest(problem=problem):
                self.notice_calls.clear()
                self.notices = notices
                code, output = self.run_watch()
                self.assertEqual(code, 0, output)
                self.assertEqual(self.notice_calls, [TAG])
                self.assertFalse(self.calls)
                self.assertFalse(self.model_log.exists())

    def test_a_named_run_github_no_longer_keeps_does_not_hold_a_verified_release(self):
        code, output = self.run_watch(status=404)
        self.assertEqual(code, 0, output)
        self.assertEqual(self.requested_runs(), [VERIFY_RUN["runId"]])
        self.assertIn("no longer kept by GitHub", output)
        self.assertTrue(self.model_log.exists())

        # A run that is gone beside one that is red or unfinished still holds.
        self.notices[TAG] = self.assets["multiple"]
        gone = {VERIFY_RUN["runId"]}
        for status, conclusion in (("completed", "failure"), ("in_progress", None)):
            with self.subTest(status=status):
                self.model_log.unlink(missing_ok=True)
                code, output = self.run_watch(self.verify(PACKAGE_RUN, status=status, conclusion=conclusion), missing=gone)
                self.assertEqual(code, 0, output)
                self.assertFalse(self.model_log.exists())

    def test_a_server_error_on_a_named_run_holds_and_retries(self):
        code, output = self.run_watch(status=503)
        self.assertEqual(code, 1, output)
        self.assertNotIn("no longer kept", output)
        self.assertFalse(self.model_log.exists())

    def test_mismatched_required_runs_hold_the_release(self):

        for change in (
            {"id": PACKAGE_RUN["runId"]}, {"head_sha": OTHER_COMMIT}, {"head_branch": "main"},
            {"repository": {"full_name": "fork/tool"}}, {"head_repository": {"full_name": "fork/tool"}},
            {"workflow_id": PACKAGE_RUN["workflowId"]}, {"path": PACKAGE_RUN["workflowFile"]},
            {"event": "workflow_dispatch"},
        ):
            with self.subTest(change=change):
                self.calls.clear()
                code, output = self.run_watch(self.verify(**change))
                self.assertEqual(code, 0, output)
                self.assertEqual(self.requested_runs(), [VERIFY_RUN["runId"]])
                self.assertFalse(self.model_log.exists())

    def test_dispatch_requires_success_from_all_named_runs(self):
        self.notices[TAG] = self.assets["multiple"]
        unrelated = self.verify(UNRELATED_RUN, conclusion="failure")
        required = {VERIFY_RUN["runId"], PACKAGE_RUN["runId"]}
        for status, conclusion in (("completed", "failure"), ("in_progress", None)):
            with self.subTest(status=status, conclusion=conclusion):
                self.calls.clear()
                pending = self.verify(PACKAGE_RUN, status=status, conclusion=conclusion)
                code, output = self.run_watch(self.verify(), pending, unrelated)
                self.assertEqual(code, 0, output)
                self.assertCountEqual(self.requested_runs(), required)
                self.assertFalse(self.model_log.exists())

        self.calls.clear()
        package = self.verify(PACKAGE_RUN, path=f"{PACKAGE_RUN['workflowFile']}@{TAG}")
        code, output = self.run_watch(self.verify(), package, unrelated)
        self.assertEqual(code, 0, output)
        self.assertCountEqual(self.requested_runs(), required)
        self.assertTrue(self.model_log.exists())

    def test_tag_moving_after_verification_does_not_wake_the_model(self):
        for moved in ({"exact_sha": OTHER_COMMIT}, {"exact_object": OTHER_TAG_OBJECT}):
            with self.subTest(moved=moved):
                self.set_remote(**moved)
                self.calls.clear()
                code, output = self.run_watch(self.verify())
                self.assertEqual(code, 0, output)
                self.assertEqual(self.requested_runs(), [VERIFY_RUN["runId"]])
                self.assertFalse(self.model_log.exists())

    def test_github_rate_limit_ends_the_tick_and_retries_on_the_next(self):
        self.set_remote(newer_pending=True)
        self.notices[NEWER_TAG] = self.assets["newer"]
        reset = "2033-05-18T03:33:20Z"
        cases = [
            (403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "2000000000"}, b"", reset),
            (403, {}, b' {"message":"You have exceeded a secondary rate limit."}', None),
            (429, {"Retry-After": "120"}, b"", None),
        ]
        for status, headers, error_message, reset_at in cases:
            with self.subTest(status=status):
                self.calls.clear()
                code, output = self.run_watch(status=status, headers=headers, error_message=error_message)
                self.assertEqual(code, 0, output)
                if reset_at:
                    self.assertIn(reset_at, output)
                self.assertEqual(self.requested_runs(), [NEWER_RUN["runId"]])
                self.assertFalse(self.model_log.exists())

        self.calls.clear()
        pending = self.verify(NEWER_RUN, head_sha=OTHER_COMMIT, status="in_progress", conclusion=None)
        code, output = self.run_watch(pending, self.verify())
        self.assertEqual(code, 0, output)
        self.assertEqual(self.requested_runs(), [NEWER_RUN["runId"], VERIFY_RUN["runId"]])
        self.assertTrue(self.model_log.exists())

    def test_a_github_forbidden_response_without_rate_limit_evidence_fails(self):
        code, output = self.run_watch(status=403)
        self.assertEqual(code, 1, output)
        self.assertFalse(self.model_log.exists())

    def test_not_modified_response_cannot_borrow_another_runs_cache(self):
        self.set_runner(status=75)
        code, output = self.run_watch(self.verify(), headers={"ETag": '"verify-run"'})
        self.assertEqual(code, 0, output)
        self.assertFalse(self.model_log.exists())

        self.set_runner()
        self.set_remote(latest=NEWER_TAG, exact_object=OTHER_TAG_OBJECT)
        self.notices[NEWER_TAG] = self.assets["same_commit"]
        self.calls.clear()
        code, output = self.run_watch(status=304)
        self.assertEqual(code, 1, output)
        self.assertEqual(self.requested_runs(), [NEWER_RUN["runId"]])
        self.assertIsNone(self.calls[-1].get_header("If-none-match"))
        self.assertFalse(self.model_log.exists())

    def test_not_modified_run_can_deliver_after_a_busy_pass(self):
        self.set_runner(status=75)
        etag = 'W/"verified-run"'
        code, output = self.run_watch(self.verify(), headers={"ETag": etag})
        self.assertEqual(code, 0, output)
        self.assertFalse(self.model_log.exists())

        self.set_runner()
        code, output = self.run_watch(status=304)
        self.assertEqual(code, 0, output)
        self.assertEqual(self.calls[-1].get_header("If-none-match"), etag)
        self.assertTrue(self.model_log.exists())

    def test_green_wake_retries_a_busy_pass_then_delivers_once(self):
        self.set_remote(newer_pending=True)
        code, output = self.run_watch(self.verify())
        self.assertEqual(code, 0, output)
        self.assertEqual(self.notice_calls, [NEWER_TAG, TAG])
        self.assertEqual(self.requested_runs(), [VERIFY_RUN["runId"]])
        self.assertTrue(self.model_log.exists())

        (self.company / "passes/release-watch.json").unlink()
        self.model_log.unlink()
        self.calls.clear()
        self.set_remote()
        self.set_runner(status=75)
        code, output = self.run_watch(self.verify())
        self.assertEqual(code, 0, output)
        self.assertFalse(self.model_log.exists())

        self.set_runner()
        code, output = self.run_watch(self.verify())
        self.assertEqual(code, 0, output)
        args = [str(self.company), "codex", "--user", "--release", "tool", REPOSITORY, TAG, COMMIT,
                f"https://github.com/{REPOSITORY}/actions/runs/{VERIFY_RUN['runId']}"]
        self.assertEqual(self.model_log.read_text().splitlines(), args)

        self.assertEqual(self.run_watch()[0], 0)
        self.assertEqual(self.requested_runs(), [VERIFY_RUN["runId"], VERIFY_RUN["runId"]])
        self.assertEqual(self.model_log.read_text().splitlines(), args)

    def test_a_manager_can_check_one_release_itself_without_a_watch_entry(self):
        (self.company / "release-watch.json").unlink()
        code, output = self.run_watch(self.verify(), command=("--verify-release", REPOSITORY, TAG))
        self.assertEqual(code, 0, output)
        self.assertIn("green", output)
        self.assertFalse(self.model_log.exists())
        code, output = self.run_watch(self.verify(conclusion="failure"), command=("--verify-release", REPOSITORY, TAG))
        self.assertEqual(code, 1, output)
        self.assertIn("held", output)

    def test_a_company_without_publisher_anchors_holds_and_says_why(self):
        for policy, why in ((None, "no pass-policy.json"), ({}, "names no publisher_anchors"),
                            ({"publisher_anchors": "gone.json"}, "gone.json are missing")):
            with self.subTest(why=why):
                path = self.company / "pass-policy.json"
                path.unlink(missing_ok=True)
                if policy is not None:
                    path.write_text(json.dumps(policy))
                self.calls.clear()
                code, output = self.run_watch(self.verify())
                self.assertEqual(code, 0, output)
                self.assertIn(f"{TAG} {COMMIT} held, ", output)
                self.assertIn(why, output)
                self.assertFalse(self.calls)
                self.assertFalse(self.model_log.exists())

    def test_older_watch_files_still_parse_and_their_workflow_is_ignored(self):
        target = {"tool": "tool", "repository": REPOSITORY, "workflow": "release.yml", "event": "push", "after": "v1.0.0"}
        (self.company / "release-watch.json").write_text(json.dumps([target]))
        code, output = self.run_watch(self.verify())
        self.assertEqual(code, 0, output)
        self.assertEqual(self.requested_runs(), [VERIFY_RUN["runId"]])
        self.assertTrue(self.model_log.exists())

    def git_unavailable(self):
        (self.company / "git").write_text("#!/bin/sh\nexit 1\n")

    def test_first_hold_in_pass_then_due_finish_across_watcher_restarts(self):
        passes = self.company / "passes"
        checkpoint = passes / "release-watch.json"
        decisions = passes / "release-dispositions.json"
        key = f"tool:{REPOSITORY}:{TAG}"
        clear = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=1)
        utc = clear.strftime("%Y-%m-%dT%H:%M:%SZ")

        def decide(action, extra=""):
            # A real child CLI, with Git down. The runner itself reports success
            # even when the manager's command fails.
            self.runner.write_text(f"""printf '#!/bin/sh\\nexit 1\\n' > "$1/git"
python3 -I "{WATCH}" "$1" {action} "$5" "$6" "$7" "$8" {extra}
echo "$?" >> "$1/called"
""")

        decide("--hold-release", utc)
        code, output = self.run_with_review()
        self.assertEqual(code, 0, output)
        self.assertEqual(self.model_log.read_text(), "0\n")
        self.assertEqual(json.loads(decisions.read_text()), {key: {"commit": COMMIT, "retry_at": utc}})
        delivered = checkpoint.read_bytes()
        self.assertEqual(json.loads(delivered)["tool"]["commit"], COMMIT)
        self.set_remote()
        self.assertEqual(self.run_watch(now=clear - timedelta(seconds=1))[0], 0)
        self.assertEqual(self.run_watch(now=clear, status=503)[0], 1)
        self.assertEqual(self.model_log.read_text(), "0\n")

        decide("--finish-release")
        self.assertEqual(self.run_with_review(now=clear)[0], 0)
        self.assertEqual(json.loads(decisions.read_text()), {key: {"commit": COMMIT, "retry_at": None}})
        self.set_remote()
        self.assertEqual(self.run_watch(now=clear)[0], 0)
        self.assertEqual(self.model_log.read_text(), "0\n0\n")
        self.assertEqual(checkpoint.read_bytes(), delivered)

    def run_with_review(self, review=None, now=None):
        # Use the watcher's fixture clock for the runner's readiness check and
        # the same synthetic public reader for any signed replacement.
        original = subprocess.run

        def dispatch(args, **kwargs):
            if args[:2] == ["/bin/bash", str(self.runner)]:
                ready = ("--release-ready", *args[6:10])
                self.assertEqual(self.run_watch(command=ready, now=now)[0], 0)
                if review:
                    review()
            return original(args, **kwargs)

        with patch("subprocess.run", side_effect=dispatch):
            return self.run_watch(self.verify(), now=now)

    def test_signed_replacement_cannot_take_over_a_live_review(self):
        decisions = self.company / "passes/release-dispositions.json"

        def review():
            self.assertFalse((self.company / "passes/release-watch.json").exists())
            self.set_remote(exact_sha=OTHER_COMMIT, exact_object=OTHER_TAG_OBJECT)
            self.notices[TAG] = self.assets["moved"]
            moved = self.verify(head_sha=OTHER_COMMIT)
            verify = ("--verify-release", REPOSITORY, TAG)
            self.assertEqual(self.run_watch(moved, command=verify)[0], 0)
            finish = ("--finish-release", "tool", REPOSITORY.upper(), TAG)
            self.assertEqual(self.run_watch(moved, command=(*finish, OTHER_COMMIT))[0], 1)
            self.assertFalse(decisions.exists())
            self.set_remote()
            self.notices[TAG] = self.assets["verified"]
            self.assertEqual(self.run_watch(status=503, command=(*finish, COMMIT))[0], 0)

        code, output = self.run_with_review(review)
        self.assertEqual(code, 0, output)
        self.assertEqual(json.loads(decisions.read_text()), {
            f"tool:{REPOSITORY}:{TAG}": {"commit": COMMIT, "retry_at": None},
        })
        self.assertEqual(self.requested_runs(), [VERIFY_RUN["runId"]] * 2)

    def test_switching_publisher_during_dispatch_requires_a_separate_review(self):
        fork = "fork/tool"
        config = self.company / "release-watch.json"
        finish = ("--finish-release", "tool", fork, TAG, COMMIT)

        def review():
            config.write_text(config.read_text().replace(REPOSITORY, fork))
            with patch("release_watch_fixture.REPOSITORY", fork):
                anchors, assets = self.signed_notices()
                (self.company / "anchors.json").write_text(anchors)
                self.notices[TAG] = assets["verified"]
                self.set_remote()
                self.assertEqual(self.run_watch(self.verify(), command=finish)[0], 1)
                stale = ("--finish-release", "tool", REPOSITORY, TAG, COMMIT)
                self.assertEqual(self.run_watch(command=stale)[0], 1)

        code, output = self.run_with_review(review)
        self.assertEqual(code, 0, output)
        self.assertFalse((self.company / "passes/release-dispositions.json").exists())
        with patch("release_watch_fixture.REPOSITORY", fork):
            self.assertEqual(self.run_watch(status=503, command=finish)[0], 1)
            self.assertEqual(self.run_watch(self.verify(), command=finish)[0], 0)

    def test_failed_dispatch_leaves_no_authority_for_an_offline_decision(self):
        passes = self.company / "passes"
        for status, expected in ((75, 0), (76, 76), (77, 0), (78, 78), (1, 1)):
            with self.subTest(status=status):
                self.set_runner(status)
                self.assertEqual(self.run_watch(self.verify())[0], expected)
                self.assertFalse((passes / "release-watch.json").exists())
                self.assertFalse((passes / ".release-dispatch.json").exists())

        # A killed watcher could leave the file behind, but cannot keep its flock.
        stale = {"tool": {"repository": REPOSITORY, "tag": TAG, "commit": COMMIT}}
        (passes / ".release-dispatch.json").write_text(json.dumps(stale))
        self.git_unavailable()
        finish = ("--finish-release", "tool", REPOSITORY, TAG, COMMIT)
        self.assertEqual(self.run_watch(command=finish)[0], 1)
        self.assertFalse((passes / "release-dispositions.json").exists())

    def test_delivery_case_change_neither_replays_nor_follows_a_moved_tag(self):
        code, output = self.run_watch(self.verify())
        self.assertEqual(code, 0, output)
        self.assertIn("no disposition", output)
        checkpoint = self.company / "passes/release-watch.json"
        checkpoint.write_text(checkpoint.read_text().replace(REPOSITORY, REPOSITORY.upper()))
        original = checkpoint.read_bytes()
        self.model_log.unlink()
        self.assertEqual(self.run_watch(self.verify())[0], 0)
        self.assertFalse(self.model_log.exists())
        self.assertEqual(self.run_watch(self.verify(), command=("--daily-intake",))[1].split()[3], COMMIT)

        self.set_remote(latest_sha=OTHER_COMMIT, exact_sha=OTHER_COMMIT, exact_object=OTHER_TAG_OBJECT)
        self.notices[TAG] = self.assets["moved"]
        moved = self.verify(head_sha=OTHER_COMMIT)
        self.assertEqual(self.run_watch(moved, command=("--daily-intake",)), (0, ""))
        self.assertEqual(self.run_watch(moved)[0], 0)
        self.assertFalse(self.model_log.exists())
        finish = ("--finish-release", "tool", REPOSITORY, TAG)
        self.assertEqual(self.run_watch(moved, command=(*finish, OTHER_COMMIT))[0], 1)
        self.assertEqual(self.run_watch(command=(*finish, COMMIT))[0], 0)
        self.assertEqual(checkpoint.read_bytes(), original)

    def test_first_decision_cannot_race_a_watcher_without_a_live_identity(self):
        # A 6a58ad37 watcher has verified A, but publishes nothing until its runner returns.
        passes = self.company / "passes"
        passes.mkdir()
        self.set_remote(exact_sha=OTHER_COMMIT, exact_object=OTHER_TAG_OBJECT)
        self.notices[TAG] = self.assets["moved"]
        hold = ("--hold-release", "tool", REPOSITORY, TAG, OTHER_COMMIT, "2033-06-01T12:00:00Z")
        with (passes / ".release-watch.lock").open("a") as watcher:
            fcntl.flock(watcher, fcntl.LOCK_EX)
            self.assertEqual(self.run_watch(self.verify(head_sha=OTHER_COMMIT), command=hold)[0], 1)
            self.assertFalse((passes / "release-dispositions.json").exists())
        self.assertEqual(self.run_watch(self.verify(head_sha=OTHER_COMMIT), command=hold)[0], 0)

    def deliver_newer(self):
        self.notices[NEWER_TAG] = self.assets["newer"]
        self.set_remote(NEWER_TAG, OTHER_COMMIT, latest_sha=OTHER_COMMIT, exact_object=OTHER_TAG_OBJECT)
        return self.run_watch(self.verify(NEWER_RUN, head_sha=OTHER_COMMIT))[0]

    def interrupt_replace(self, path):
        replace = os.replace

        def interrupt(source, destination):
            if destination == path:
                raise OSError("interrupted")
            replace(source, destination)

        return patch("os.replace", side_effect=interrupt)

    def review_state(self):
        result = subprocess.run(["python3", "-I", str(WATCH), ".", "--review-state"], cwd=self.company,
                                capture_output=True, check=True)
        return json.loads(result.stdout)

    def test_interrupted_checkpoint_advance_preserves_offline_review_after_restart(self):
        self.assertEqual(self.run_watch(self.verify())[0], 0)
        checkpoint = self.company / "passes/release-watch.json"
        first = checkpoint.read_bytes()
        with self.interrupt_replace(checkpoint):
            self.assertEqual(self.deliver_newer(), 1)
        self.assertEqual(checkpoint.read_bytes(), first)
        self.assertEqual(self.review_state(), {"delivery": {f"tool:{REPOSITORY}:{TAG}": COMMIT}, "disposition": {}})
        self.assertEqual(self.deliver_newer(), 0)
        second = checkpoint.read_bytes()
        self.assertEqual(json.loads(second)["tool"]["tag"], NEWER_TAG)
        self.assertEqual(self.model_log.read_text().count(NEWER_TAG), 2)

        self.set_remote(latest_sha=OTHER_COMMIT, exact_sha=OTHER_COMMIT, exact_object=OTHER_TAG_OBJECT)
        self.notices[TAG] = self.assets["moved"]
        moved = self.verify(head_sha=OTHER_COMMIT)
        self.assertEqual(self.run_watch(moved, command=("--daily-intake",)), (0, ""))
        for action in ("--release-ready", "--finish-release"):
            command = (action, "tool", REPOSITORY, TAG, OTHER_COMMIT)
            self.assertEqual(self.run_watch(moved, command=command)[0], 1)
        self.git_unavailable()
        for tag, commit in ((TAG, COMMIT), (NEWER_TAG, OTHER_COMMIT)):
            result = subprocess.run(["python3", "-I", str(WATCH), ".", "--finish-release", "tool",
                                     REPOSITORY.upper(), tag, commit], cwd=self.company, capture_output=True,
                                    env={"PATH": str(self.company) + os.pathsep + os.environ["PATH"]})
            self.assertEqual(result.returncode, 0, result)
        self.assertEqual(checkpoint.read_bytes(), second)
        self.assertEqual(len(json.loads((self.company / "passes/release-dispositions.json").read_text())), 2)

    def test_disputed_delivery_survives_newer_wake_and_interrupted_reopen(self):
        passes = self.company / "passes"
        checkpoint = passes / "release-watch.json"
        decisions = passes / "release-dispositions.json"
        key = f"tool:{REPOSITORY}:{TAG}"
        release = ("tool", REPOSITORY, TAG, COMMIT)
        utc = CLEAR_AT.strftime("%Y-%m-%dT%H:%M:%SZ")
        # The current writer verified C before the old watcher saved A.
        self.set_remote(latest_sha=OTHER_COMMIT, exact_sha=OTHER_COMMIT, exact_object=OTHER_TAG_OBJECT)
        self.notices[TAG] = self.assets["moved"]
        hold = ("--hold-release", "tool", REPOSITORY, TAG, OTHER_COMMIT, utc)
        moved = self.verify(head_sha=OTHER_COMMIT)
        self.assertEqual(self.run_watch(moved, command=hold, now=BEFORE_CLEAR)[0], 0)
        other = {"other:publisher/other:v2.0.0": {"commit": COMMIT, "retry_at": utc}}
        decisions.write_text(json.dumps({**json.loads(decisions.read_text()), **other}))
        prior = decisions.read_bytes()
        checkpoint.write_text(json.dumps({"tool": {"repository": REPOSITORY.upper(), "tag": TAG, "commit": COMMIT}}))
        reopen = ("--reopen-release", *release, OTHER_COMMIT, utc)
        self.assertEqual(self.run_watch(moved, command=reopen)[0], 1)
        self.assertEqual(self.run_watch(moved, now=CLEAR_AT)[0], 0)
        self.assertFalse(self.model_log.exists())
        self.set_remote()
        self.notices[TAG] = self.assets["verified"]
        code, log = self.run_watch(self.verify(), now=CLEAR_AT)
        self.assertEqual(code, 0)
        for field in (*release, OTHER_COMMIT, utc):
            self.assertIn(field, log)
        for sha in (COMMIT, OTHER_COMMIT):
            for action in ("--finish-release", "--release-ready"):
                self.assertEqual(self.run_watch(command=(action, *release[:3], sha))[0], 1)
        self.assertEqual(self.run_watch(self.verify(), command=("--daily-intake",)), (0, ""))
        self.assertFalse(self.model_log.exists())
        self.assertEqual(self.deliver_newer(), 0)
        latest = checkpoint.read_bytes()
        self.assertEqual(json.loads(latest)["tool"]["tag"], NEWER_TAG)
        self.set_remote()
        self.assertEqual(self.run_watch(self.verify(), command=("--daily-intake",)), (0, ""))
        self.assertEqual(self.run_watch(self.verify(), command=(*reopen[:-1], "final"))[0], 1)
        self.assertEqual(self.run_watch(self.verify(conclusion="failure"), command=reopen)[0], 1)
        self.assertEqual(decisions.read_bytes(), prior)
        self.assertFalse(list(passes.glob("release-dispute-*.json")))

        with self.interrupt_replace(decisions):
            self.assertEqual(self.run_watch(self.verify(), command=reopen)[0], 1)
        self.assertEqual(decisions.read_bytes(), prior)
        snapshot = self.review_state()
        self.assertEqual(snapshot["delivery"][key], COMMIT)
        self.assertEqual(snapshot["disposition"], json.loads(prior))
        archive, = passes.glob("release-dispute-*.json")
        evidence = archive.read_bytes()
        self.assertEqual(json.loads(evidence), {"delivery": {key: COMMIT}, "disposition": {key: json.loads(prior)[key]}})
        self.assertEqual(self.run_watch(self.verify(), command=("--daily-intake",)), (0, ""))
        self.assertEqual(self.run_watch(self.verify(), command=reopen)[0], 0)
        self.assertEqual(self.review_state(), {**snapshot, "disposition": other})
        self.assertEqual(self.run_watch()[0], 0)
        code, line = self.run_watch(self.verify(), command=("--daily-intake",))
        self.assertEqual((code, tuple(line.split()[:4])), (0, release))
        self.assertEqual(self.run_watch(command=("--finish-release", *release))[0], 0)
        self.assertEqual(self.run_watch(self.verify(), command=reopen)[0], 1)
        self.assertEqual(self.run_watch(command=("--daily-intake",)), (0, ""))
        self.assertEqual(json.loads(decisions.read_text()), {**other, key: {"commit": COMMIT, "retry_at": None}})
        self.assertEqual(archive.read_bytes(), evidence)
        self.assertEqual(checkpoint.read_bytes(), latest)
        self.assertEqual(self.model_log.read_text().count("--release"), 1)

    def test_conflict_does_not_block_an_older_due_hold_or_another_tool(self):
        self.hold_delivered_release()
        passes = self.company / "passes"
        decisions = passes / "release-dispositions.json"
        conflict = {f"tool:{REPOSITORY}:{NEWER_TAG}": {"commit": COMMIT, "retry_at": None}}
        decisions.write_text(json.dumps({**json.loads(decisions.read_text()), **conflict}))
        before = decisions.read_bytes()
        checkpoint = {"repository": REPOSITORY, "tag": NEWER_TAG, "commit": OTHER_COMMIT}
        (passes / "release-watch.json").write_text(json.dumps({"tool": checkpoint}))
        config = self.company / "release-watch.json"
        target, = json.loads(config.read_text())
        config.write_text(json.dumps([target, {**target, "tool": "other"}]))
        self.set_remote(newer_pending=True)
        self.model_log.unlink()
        code, lines = self.run_watch(self.verify(), command=("--daily-intake",), now=CLEAR_AT)
        self.assertEqual(code, 0)
        self.assertEqual([line.split()[:4] for line in lines.splitlines()],
                         [[name, REPOSITORY, TAG, COMMIT] for name in ("tool", "other")])
        self.assertEqual(self.run_watch(self.verify(), now=CLEAR_AT)[0], 0)
        self.assertEqual(self.model_log.read_text().splitlines().count(TAG), 2)
        self.assertEqual(decisions.read_bytes(), before)
        self.assertEqual(json.loads((passes / "release-watch.json").read_text())["tool"], checkpoint)

    def test_explicit_review_of_a_legacy_finish_at_a_changed_publisher(self):
        self.assertEqual(self.run_watch(self.verify())[0], 0)
        fork = "fork/tool"
        config = self.company / "release-watch.json"
        original = config.read_text()
        config.write_text(original.replace(REPOSITORY, fork))
        # Old --finish-release tool TAG COMMIT wrote exactly this, even offline.
        decisions = self.company / "passes/release-dispositions.json"
        key = f"tool:{fork}:{TAG}"
        decisions.write_text(json.dumps({key: {"commit": COMMIT, "retry_at": None}}))
        prior = decisions.read_bytes()
        release = ("tool", fork, TAG, COMMIT)
        reopen = ("--reopen-misattributed", *release, REPOSITORY)
        with patch("release_watch_fixture.REPOSITORY", fork):
            anchors, assets = self.signed_notices()
            (self.company / "anchors.json").write_text(anchors)
            self.set_remote()
            self.notices[TAG] = assets["untrusted"]
            self.assertEqual(self.run_watch(command=reopen)[0], 1)
            self.notices[TAG] = assets["verified"]
            self.assertEqual(self.run_watch(self.verify(), command=(*reopen[:-1], "unrelated/tool"))[0], 1)
            code, log = self.run_watch()
            self.assertEqual(code, 0)
            for field in (REPOSITORY, fork, TAG, COMMIT):
                self.assertIn(field, log)
            self.assertEqual(self.run_watch(command=("--release-ready", *release))[0], 77)
            self.assertEqual(decisions.read_bytes(), prior)
            self.assertEqual(self.run_watch(self.verify(), command=reopen)[0], 0)
            self.assertEqual(json.loads(decisions.read_text()), {})
            self.assertEqual(self.run_watch(command=("--release-ready", *release))[0], 0)
            self.assertEqual(self.run_watch(self.verify())[0], 0)
            self.assertEqual(json.loads(decisions.read_text()), {})
            self.assertEqual(self.run_watch(command=("--finish-release", *release))[0], 0)
            self.assertEqual(self.run_watch(self.verify(), command=reopen)[0], 1)
        config.write_text(original)
        self.git_unavailable()
        self.assertEqual(self.run_watch(command=("--finish-release", "tool", REPOSITORY, TAG, COMMIT))[0], 0)
        self.assertEqual(set(json.loads(decisions.read_text())), {key, f"tool:{REPOSITORY}:{TAG}"})

    def test_reopened_fork_review_survives_a_newer_delivery_and_restart(self):
        self.assertEqual(self.run_watch(self.verify())[0], 0)
        passes = self.company / "passes"
        fork = "fork/tool"
        config = self.company / "release-watch.json"
        config.write_text(config.read_text().replace(REPOSITORY, fork.upper()))
        release = ("tool", fork, TAG, COMMIT)
        key = ":".join(release[:3])
        final = {key: {"commit": COMMIT, "retry_at": None}}
        decisions = passes / "release-dispositions.json"
        decisions.write_text(json.dumps(final))
        reopen = ("--reopen-misattributed", *release, REPOSITORY.upper())
        with patch("release_watch_fixture.REPOSITORY", fork):
            anchors, assets = self.signed_notices()
            (self.company / "anchors.json").write_text(anchors)
            self.notices = {TAG: assets["verified"], NEWER_TAG: assets["newer"]}
            self.set_remote(newer_pending=True)
            newer = self.verify(NEWER_RUN, head_sha=OTHER_COMMIT)
            self.assertEqual(self.run_watch(newer)[0], 0)
            self.model_log.unlink()
            checkpoint = (passes / "release-watch.json").read_bytes()
            deliveries = {f"tool:{REPOSITORY}:{TAG}": COMMIT, f"tool:{fork}:{NEWER_TAG}": OTHER_COMMIT}
            self.assertEqual(self.review_state()["delivery"], deliveries)

            # A shared commit and even a green manual check cannot reopen a finish.
            self.assertEqual(self.run_watch(self.verify(), command=("--verify-release", fork, TAG))[0], 0)
            self.assertEqual(self.run_watch(self.verify(head_sha=OTHER_COMMIT), command=reopen)[0], 1)
            self.assertEqual(self.review_state(), {"delivery": deliveries, "disposition": final})
            for path in (passes / "release-reopened.json", decisions):
                with self.interrupt_replace(path):
                    self.assertEqual(self.run_watch(self.verify(), command=reopen)[0], 1)
                self.assertEqual(self.review_state(), {"delivery": deliveries, "disposition": final})
                self.assertEqual(self.run_watch(command=("--release-ready", *release))[0], 77)

            self.assertEqual(self.run_watch(self.verify(), command=reopen)[0], 0)
            self.assertEqual(self.review_state(), {"delivery": deliveries, "reopened": {key: COMMIT}, "disposition": {}})
            self.assertEqual(self.run_watch()[0], 0)
            code, lines = self.run_watch(newer, self.verify(conclusion="failure"), command=("--daily-intake",))
            self.assertEqual((code, [line.split()[2] for line in lines.splitlines()]), (0, [NEWER_TAG]))
            code, lines = self.run_watch(newer, self.verify(), command=("--daily-intake",))
            self.assertEqual(code, 0)
            self.assertEqual([tuple(line.split()[:4]) for line in lines.splitlines()],
                             [("tool", fork, NEWER_TAG, OTHER_COMMIT), release])
            self.assertEqual(lines.splitlines()[-1].split()[-1], "review-only")
            self.assertFalse(self.model_log.exists())

            self.set_remote(latest_sha=OTHER_COMMIT, exact_sha=OTHER_COMMIT, exact_object=OTHER_TAG_OBJECT)
            self.notices[TAG] = assets["moved"]
            moved = self.verify(head_sha=OTHER_COMMIT)
            self.assertEqual(self.run_watch(moved, command=("--daily-intake",)), (0, ""))
            self.assertEqual(self.run_watch(moved)[0], 0)
            for action in ("--finish-release", "--release-ready"):
                self.assertEqual(self.run_watch(moved, command=(action, *release[:3], OTHER_COMMIT))[0], 1)
            self.git_unavailable()
            result = subprocess.run(["python3", "-I", str(WATCH), ".", "--finish-release", *release],
                                    cwd=self.company, env={"PATH": str(self.company) + os.pathsep + os.environ["PATH"]},
                                    capture_output=True)
            self.assertEqual(result.returncode, 0, result)
            self.assertEqual(self.review_state(), {"delivery": deliveries, "disposition": final})
            self.assertEqual((passes / "release-watch.json").read_bytes(), checkpoint)
            self.assertFalse(self.model_log.exists())

    def test_final_blocks_older_fresh_tags_even_when_the_final_tag_disappears(self):
        finish = ("--finish-release", "tool", REPOSITORY.upper(), TAG, COMMIT)
        self.assertEqual(self.run_watch(self.verify(), command=finish)[0], 0)
        self.set_remote(OLDER_TAG, OTHER_COMMIT, exact_object=OTHER_TAG_OBJECT, latest_sha=OTHER_COMMIT)
        self.notices[OLDER_TAG] = self.assets["older"]
        older = self.verify(OLDER_RUN, head_sha=OTHER_COMMIT)
        self.assertEqual(self.run_watch(older)[0], 0)
        self.assertFalse(self.model_log.exists())
        self.assertEqual(self.run_watch(older, command=("--daily-intake",)), (0, ""))
        self.assertEqual(self.notice_calls, [TAG])
        for tool, repository, expected in (("tool", REPOSITORY.upper(), 77), ("other", REPOSITORY, 0),
                                           ("tool", "fork/tool", 0)):
            ready = ("--release-ready", tool, repository, OLDER_TAG, OTHER_COMMIT)
            self.assertEqual(self.run_watch(command=ready)[0], expected)
        self.assertEqual(self.deliver_newer(), 0)
        self.assertIn(NEWER_TAG, self.model_log.read_text())

    def test_newer_release_gets_a_turn_before_an_unresolved_due_hold(self):
        self.hold_delivered_release()
        self.model_log.unlink()
        self.set_remote(newer_pending=True)
        self.notices[NEWER_TAG] = self.assets["newer"]
        newer = self.verify(NEWER_RUN, head_sha=OTHER_COMMIT)
        code, lines = self.run_watch(newer, self.verify(), command=("--daily-intake",), now=CLEAR_AT)
        self.assertEqual(code, 0)
        self.assertEqual([line.split()[2] for line in lines.splitlines()], [NEWER_TAG, TAG])
        self.assertEqual(lines.splitlines()[-1].split()[-1], "review-only")
        self.assertEqual(self.run_watch(newer, self.verify(), now=CLEAR_AT)[0], 0)
        self.assertIn(NEWER_TAG, self.model_log.read_text())
        finish = ("--finish-release", "tool", REPOSITORY, NEWER_TAG, OTHER_COMMIT)
        self.assertEqual(self.run_watch(command=finish)[0], 0)
        ready = ("--release-ready", "tool", REPOSITORY, TAG, COMMIT)
        self.assertEqual(self.run_watch(command=ready, now=CLEAR_AT)[0], 0)
        self.assertEqual(self.run_watch(self.verify(), now=CLEAR_AT)[0], 0)
        self.assertEqual(self.model_log.read_text().splitlines().count(TAG), 1)
        self.assertEqual(self.review_state()["delivery"], {f"tool:{REPOSITORY}:{NEWER_TAG}": OTHER_COMMIT})

    def legacy_finish(self):
        passes = self.company / "passes"
        passes.mkdir()
        original = {"tool": {"repository": "old/tool", "tag": TAG, "commit": COMMIT}}
        (passes / "release-watch.json").write_text(json.dumps(original))
        final = {f"tool:{REPOSITORY}:{TAG}": {"commit": COMMIT, "retry_at": None}}
        decisions = passes / "release-dispositions.json"
        decisions.write_text(json.dumps(final))
        release = ("tool", REPOSITORY, TAG, COMMIT)
        reopen = ("--reopen-misattributed", *release, "old/tool")
        return decisions, final, release, reopen

    def test_replaying_legacy_repair_cannot_erase_a_fresh_manual_finish(self):
        decisions, final, release, reopen = self.legacy_finish()
        with self.interrupt_replace(decisions):
            self.assertEqual(self.run_watch(self.verify(), command=reopen)[0], 1)
        self.assertEqual(self.run_watch(self.verify(), command=reopen)[0], 0)
        self.assertEqual(self.review_state()["disposition"], {})
        self.assertEqual(self.run_watch(self.verify(), command=("--finish-release", *release))[0], 0)
        self.assertEqual(self.run_watch(self.verify(), command=reopen)[0], 1)
        self.assertEqual(self.review_state()["disposition"], final)

    def test_an_old_dispute_archive_cannot_authorize_an_offline_fork_decision(self):
        decisions, _, release, reopen = self.legacy_finish()
        with self.interrupt_replace(decisions.with_name("release-reopened.json")):
            self.assertEqual(self.run_watch(self.verify(), command=reopen)[0], 1)
        # A previous pack removed the final after archiving, with no saved fork proof.
        self.assertEqual(len(list(decisions.parent.glob("release-dispute-*.json"))), 1)
        decisions.write_text("{}")
        self.git_unavailable()
        self.assertEqual(self.run_watch(command=("--finish-release", *release))[0], 1)
        self.assertEqual(self.review_state(), {"delivery": {f"tool:old/tool:{TAG}": COMMIT}, "disposition": {}})

    def test_due_hold_cannot_roll_back_newer_delivery_with_different_repository_case(self):
        self.hold_delivered_release()
        checkpoint = self.company / "passes/release-watch.json"
        newer = {"tool": {"repository": REPOSITORY.upper(), "tag": NEWER_TAG, "commit": OTHER_COMMIT}}
        checkpoint.write_text(json.dumps(newer))
        first = self.model_log.read_text()
        self.assertEqual(self.run_watch(self.verify(), now=CLEAR_AT)[0], 0)
        self.assertEqual(self.model_log.read_text(), first * 2)
        self.assertEqual(json.loads(checkpoint.read_text()), newer)

    def test_invalid_decision_at_return_cannot_confirm_delivery(self):
        passes = self.company / "passes"
        decisions = passes / "release-dispositions.json"
        release = ("tool", REPOSITORY, TAG, COMMIT)
        for row in (None, {"commit": COMMIT}, {"commit": "bad", "retry_at": None},
                    {"commit": COMMIT, "retry_at": False},
                    {"commit": COMMIT, "retry_at": "2033-02-30T12:00:00Z"},
                    {"commit": OTHER_COMMIT, "retry_at": None}):
            with self.subTest(row=row):
                decisions.unlink(missing_ok=True)
                data = json.dumps({f"tool:{REPOSITORY}:{TAG}": row})
                self.runner.write_text(f"""echo '{data}' > "$1/passes/release-dispositions.json"\n""")
                code, output = self.run_watch(self.verify())
                self.assertEqual(code, 1, output)
                self.assertNotIn("delivered to the manager", output)
                self.assertFalse((passes / "release-watch.json").exists())
                self.assertEqual(self.run_watch(command=("--release-ready", *release))[0], 1)
                self.assertEqual(self.run_watch(command=("--finish-release", *release))[0], 1)
                self.assertEqual(decisions.read_text().strip(), data)

    def test_first_decisions_cannot_hide_a_different_commit_from_intake(self):
        intake = ("--daily-intake",)
        release = ("tool", REPOSITORY, TAG, COMMIT)
        ready = ("--release-ready", *release)
        clear = CLEAR_AT.strftime("%Y-%m-%dT%H:%M:%SZ")
        decisions = self.company / "passes/release-dispositions.json"
        code, line = self.run_watch(self.verify(), command=intake, now=BEFORE_CLEAR)
        self.assertEqual(code, 0)
        self.assertEqual(tuple(line.split()[:4]), release)

        for action, extra in (("--hold-release", [clear]), ("--finish-release", [])):
            with self.subTest(action=action):
                wrong = (action, "tool", REPOSITORY, TAG, OTHER_COMMIT, *extra)
                code, output = self.run_watch(self.verify(), command=wrong, now=BEFORE_CLEAR)
                self.assertEqual(code, 1, output)
                self.assertFalse(decisions.exists())
                self.assertEqual(self.run_watch(self.verify(), command=intake, now=BEFORE_CLEAR), (0, line))
                self.assertEqual(self.run_watch(command=ready, now=BEFORE_CLEAR)[0], 0)

        hold = ("--hold-release", *release, clear)
        self.assertEqual(self.run_watch(self.verify(), command=hold, now=BEFORE_CLEAR)[0], 0)
        self.assertEqual(self.run_watch(command=ready, now=BEFORE_CLEAR)[0], 77)
        self.assertEqual(self.run_watch(command=intake, now=BEFORE_CLEAR), (0, ""))
        self.assertEqual(self.run_watch(self.verify(), command=intake, now=CLEAR_AT), (0, line))
        self.assertEqual(self.run_watch(command=ready, now=CLEAR_AT)[0], 0)
        held = decisions.read_bytes()
        self.git_unavailable()
        wrong = ("--finish-release", "tool", REPOSITORY, TAG, OTHER_COMMIT)
        self.assertEqual(self.run_watch(command=wrong, now=CLEAR_AT)[0], 1)
        self.assertEqual(decisions.read_bytes(), held)
        finish = ("--finish-release", *release)
        self.assertEqual(self.run_watch(command=finish, now=CLEAR_AT)[0], 0)
        self.assertEqual(self.run_watch(command=ready, now=CLEAR_AT)[0], 77)
        self.set_remote()
        self.assertEqual(self.run_watch(command=intake, now=CLEAR_AT), (0, ""))
        self.assertFalse(self.model_log.exists())

    def test_first_decision_requires_verified_evidence_without_delivery(self):
        finish = ("--finish-release", "tool", REPOSITORY, TAG, COMMIT)
        decisions = self.company / "passes/release-dispositions.json"
        for status in (429, 503):
            with self.subTest(status=status):
                self.assertEqual(self.run_watch(command=finish, status=status)[0], 1)
                self.assertFalse(decisions.exists())
        self.assertEqual(self.run_watch(self.verify(conclusion="failure"), command=finish)[0], 1)
        self.set_remote(exact_object=OTHER_TAG_OBJECT)
        self.assertEqual(self.run_watch(self.verify(), command=finish)[0], 1)
        self.git_unavailable()
        self.assertEqual(self.run_watch(command=finish)[0], 1)
        self.assertFalse(decisions.exists())

    def test_delivered_commit_binds_first_decision_offline(self):
        self.assertEqual(self.run_watch(self.verify())[0], 0)
        self.notice_calls.clear()
        self.git_unavailable()
        finish = ("--finish-release", "tool", REPOSITORY.upper(), TAG)
        self.assertEqual(self.run_watch(command=(*finish, OTHER_COMMIT))[0], 1)
        self.assertFalse((self.company / "passes/release-dispositions.json").exists())
        self.assertEqual(self.run_watch(command=(*finish, COMMIT))[0], 0)
        self.assertFalse(self.notice_calls)

    def hold_delivered_release(self):
        code, output = self.run_watch(self.verify(), now=BEFORE_CLEAR)
        self.assertEqual(code, 0, output)
        self.assertTrue(self.model_log.exists())
        state = self.company / "passes/release-watch.json"
        checkpoint = state.read_bytes()
        command = ("--hold-release", "tool", REPOSITORY, TAG, COMMIT, CLEAR_AT.strftime("%Y-%m-%dT%H:%M:%SZ"))
        code, output = self.run_watch(command=command, now=BEFORE_CLEAR)
        self.assertEqual(code, 0, output)
        self.assertEqual(state.read_bytes(), checkpoint)

    def test_delayed_decisions_cannot_follow_a_tool_to_a_fork(self):
        self.hold_delivered_release()
        decisions = self.company / "passes/release-dispositions.json"
        held = decisions.read_bytes()
        fork = "fork/tool"
        target = {"tool": "tool", "repository": fork, "after": "v1.0.0"}
        (self.company / "release-watch.json").write_text(json.dumps([target]))

        for action, extra in (("--finish-release", []), ("--hold-release", ["2099-06-01T12:00:00Z"])):
            for repository, expected in (([REPOSITORY], 1), ([], 2)):
                with self.subTest(action=action, repository=repository):
                    args = [action, "tool", *repository, TAG, COMMIT, *extra]
                    result = subprocess.run(["python3", "-I", str(WATCH), ".", *args], cwd=self.company,
                                            capture_output=True)
                    self.assertEqual(result.returncode, expected, result)
                    self.assertEqual(decisions.read_bytes(), held)

        ready = ("--release-ready", "tool", fork, TAG, COMMIT)
        self.assertEqual(self.run_watch(command=ready)[0], 0)
        finish = ("--finish-release", "tool", fork.upper(), TAG, COMMIT)
        # The original publisher's delivery cannot stand in for the fork's proof.
        self.assertEqual(self.run_watch(command=finish)[0], 1)
        self.assertEqual(decisions.read_bytes(), held)
        with patch("release_watch_fixture.REPOSITORY", fork):
            anchors, assets = self.signed_notices()
            (self.company / "anchors.json").write_text(anchors)
            self.notices[TAG] = assets["verified"]
            self.set_remote()
            self.assertEqual(self.run_watch(self.verify(), command=finish)[0], 0)
        self.assertEqual(self.run_watch(command=ready)[0], 77)
        self.assertEqual(json.loads(decisions.read_text()), {
            **json.loads(held), f"tool:{fork}:{TAG}": {"commit": COMMIT, "retry_at": None},
        })

    def test_a_held_release_wakes_after_clear_then_a_final_outcome_stops_replay(self):
        self.hold_delivered_release()
        state = self.company / "passes/release-watch.json"
        checkpoint = state.read_bytes()
        first_pass = self.model_log.read_text().splitlines()

        self.calls.clear()
        self.notice_calls.clear()
        code, output = self.run_watch(now=BEFORE_CLEAR)
        self.assertEqual(code, 0, output)
        self.assertFalse(self.calls or self.notice_calls)
        self.assertEqual(self.model_log.read_text().splitlines(), first_pass)
        self.assertEqual(state.read_bytes(), checkpoint)

        code, output = self.run_watch(now=CLEAR_AT, status=429, headers={"Retry-After": "120"})
        self.assertEqual(code, 0, output)
        self.assertEqual(self.requested_runs(), [VERIFY_RUN["runId"]])
        self.assertEqual(self.model_log.read_text().splitlines(), first_pass)

        after_reset = CLEAR_AT + timedelta(minutes=3)
        self.set_remote(newer_pending=True)
        code, output = self.run_watch(self.verify(), now=after_reset)
        self.assertEqual(code, 0, output)
        self.assertEqual(self.model_log.read_text().splitlines(), first_pass * 2)
        self.assertEqual(state.read_bytes(), checkpoint)

        code, output = self.run_watch(command=("--finish-release", "tool", REPOSITORY, TAG, COMMIT), now=after_reset)
        self.assertEqual(code, 0, output)
        self.calls.clear()
        self.notice_calls.clear()
        code, output = self.run_watch(now=after_reset + timedelta(minutes=1))
        self.assertEqual(code, 0, output)
        self.assertEqual(self.notice_calls, [NEWER_TAG])
        self.assertFalse(self.calls)
        self.assertEqual(self.model_log.read_text().splitlines(), first_pass * 2)
        self.assertEqual(state.read_bytes(), checkpoint)

    def test_daily_intake_lists_pending_candidates_and_a_due_hold_without_dispatch(self):
        self.hold_delivered_release()
        state = self.company / "passes/release-watch.json"
        checkpoint = json.loads(state.read_text())
        state.write_text(json.dumps({**checkpoint, "second": checkpoint["tool"]}))
        prior = state.read_bytes()
        self.model_log.unlink()
        config = self.company / "release-watch.json"
        config.write_text(json.dumps([
            {"tool": "tool", "repository": REPOSITORY, "after": TAG},
            {"tool": "second", "repository": REPOSITORY, "after": "v1.0.0"},
        ]))
        command = ("--daily-intake",)
        for now, expected in ((BEFORE_CLEAR, ["second"]), (CLEAR_AT, ["tool", "second"])):
            code, output = self.run_watch(self.verify(), now=now, command=command)
            self.assertEqual(code, 0, output)
            self.assertEqual([line.split()[0] for line in output.splitlines()], expected)
            self.assertTrue(all(f"{TAG} {COMMIT}" in line for line in output.splitlines()))
            self.assertEqual(state.read_bytes(), prior)
            self.assertFalse(self.model_log.exists())
        for tool in ("tool", "second"):
            finish = ("--finish-release", tool, REPOSITORY, TAG, COMMIT)
            self.assertEqual(self.run_watch(command=finish, now=CLEAR_AT)[0], 0)
        self.assertEqual(self.run_watch(now=CLEAR_AT, command=command), (0, ""))

    def test_a_tag_that_moves_during_held_release_verification_does_not_wake(self):
        self.hold_delivered_release()
        first_pass = self.model_log.read_text()
        self.set_remote(exact_sha=OTHER_COMMIT)

        code, output = self.run_watch(self.verify(), now=CLEAR_AT)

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
        package = self.company / "sandbox/rer/node_modules/@runeditrun/rer"
        latest = package / "global/update/latest.mjs"
        latest.parent.mkdir(parents=True)
        latest.write_text('console.log("1.2.3");\n')
        rer = package / "global/rer.mjs"
        rer.write_text('import fs from "node:fs"; console.log(JSON.parse(fs.readFileSync(new URL("../package.json", import.meta.url))).version);')
        installed = package / "package.json"
        installed.write_text('{"version":"1.2.2"}')
        settings = self.company / "creds/rer-business/starter.json"
        settings.parent.mkdir(parents=True)
        settings.write_text(json.dumps({"folder": str(self.company), "node": self.node, "rer": str(rer)}))
        deferred = subprocess.run(args, env=env, capture_output=True)
        self.assertEqual(deferred.returncode, 78, deferred.stderr)
        self.assertFalse(self.model_log.exists())
        self.assertEqual((self.company / "work/rer-update").read_text().strip(), "1.2.3")
        installed.write_text('{"version":"1.2.3"}')
        subprocess.run(args, env=env, check=True)  # A hosted wake can call the runner without the watcher.
        self.assertTrue(self.model_log.read_text())
        self.model_log.unlink()

        config.write_bytes(watched_targets)
        code, output = self.run_watch(self.verify(), command=("--finish-release", "tool", REPOSITORY, TAG, COMMIT))
        self.assertEqual(code, 0, output)
        result = subprocess.run(args, env=env, capture_output=True)
        self.assertEqual(result.returncode, 77, result.stderr)
        self.assertFalse(self.model_log.exists())


if __name__ == "__main__":
    unittest.main()
