"""The next call can use what the door returned. A held one reports the matching ask."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

DOOR_CALL = Path(__file__).resolve().parent.parent / "door-call.py"
APPROVAL = {"id": "a-1", "url": "https://help.example/agents/approvals/a-1", "expires_at": "2027-01-22T00:00:00.000Z"}
READ = {"business": "b", "owner": "o", "installation": "i", "native_owner": "n", "actor": "me", "tool": "help.publish", "rule": "ask",
        "decision": "d", "summary_sha256": "s", "effect": "e", "policy": {"revision": 1}, "summary": {"items": ["The words"]}}
NEED = {"kind": "company_review", "action": "Review a-1", "words": "Asks for a yes.", "page": "/business/b/native-approvals/1"}

# The Business: a new access on every app.access, as the real one gives, and a log of every call.
RER = """#!{python}
import json, os, sys
tool, args = sys.argv[3], sys.argv[4:]
assert sys.argv[1:3] == ["business", "call"]
if tool != "app.access":
    assert args == ["--args-file", "-", "--json"]
given = json.loads(sys.stdin.read() if "-" in args else args[args.index("--args") + 1])
with open("{log}", "a") as log:
    print(json.dumps([tool, given]), file=log)
if tool == "app.access":
    print(json.dumps({{"access_token": "access-" + os.urandom(4).hex(), "resource": "{door}"}}))
elif tool == "native_approval.reference" and os.path.exists("{log}.refuse"):
    print(json.dumps({{"code": "native_approval_held", "message": "This approval is over."}}))
    sys.exit(1)
elif tool == "native_approval.reference":
    print(json.dumps({{"need": {need}, "quote": {{"lines": ["The words"]}}, "act_by": "2027-01-22"}}))
elif tool == "session.report" and given.get("state") == "working" and os.path.exists("{log}.reply"):
    with open("{log}.reply") as reply:
        status, out, err = json.load(reply)
    sys.stdout.write(out)
    sys.stderr.write(err)
    sys.exit(status)
elif tool == "read_handover":
    print(json.dumps({{"sessions": [{{"session": "old", "state": "finished"}}, {{"session": "setup-1", "state": "working"}}]}}))
else:
    print(json.dumps({{**given, "reported_at": "now"}}))
"""


class HeldCall(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root, self.calls, self.request = Path(scratch.name), [], None
        test, maker = self, {}

        class Door(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                rpc = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                params = rpc["params"]
                key, access, status = params.get("arguments", {}).get("idempotency_key"), self.headers["Authorization"], 200
                test.calls.append(params.get("name", rpc["method"]))
                if rpc["method"] == "tools/list":
                    body = {"result": {"tools": [{"name": "help.read", "_meta": {"com.runeditrun/scope": "cases:read"}}]}}
                elif params["name"] == "help.read":
                    body = {"result": {"structuredContent": test.cases[params["arguments"]["index"]]}}
                elif params["name"] == "help.refuse":
                    body = {"result": {"isError": True, "content": [{"type": "text", "text": "somebody wrote since"}]}}
                elif params["name"] == "native_approval.read":
                    # Only the access that made a request reads it.
                    status = 200 if maker.get(key) == access else 404
                    body = {"result": {"structuredContent": READ}} if status == 200 else {"error": {"message": "unavailable"}}
                else:
                    maker[key] = access
                    error = {"code": "approval_required", "approval": APPROVAL, **({"business_request": test.request} if test.request else {})}
                    body = {"result": {"isError": True, "content": [], "_meta": {"com.runeditrun/error": error}}}
                sent = json.dumps({"jsonrpc": "2.0", "id": 1, **body}).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(sent)))
                self.end_headers()
                self.wfile.write(sent)

        server = HTTPServer(("127.0.0.1", 0), Door)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        rer = self.root / "rer"
        rer.write_text(RER.format(python=sys.executable, log=self.root / "log", need=repr(NEED), door=f"http://127.0.0.1:{server.server_port}/mcp"))
        rer.chmod(0o755)

    def run_door(self, *args, rows=(), **env):
        self.calls.clear()
        (self.root / "log").unlink(missing_ok=True)
        done = subprocess.run([sys.executable, "-I", str(DOOR_CALL), "help", *args], input="\n".join(map(json.dumps, rows)),
                              capture_output=True, text=True, timeout=60,
                              env={"PATH": f"{self.root}:{os.environ['PATH']}", "HOME": str(self.root),
                                   "TMPDIR": str(self.root), "RER_OWN_KEYS": str(self.root / "keys"), **env})
        log = self.root / "log"
        return done, [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def publish(self, **env):
        done, said = self.run_door("call", "help.publish", "--scopes", "help.publish", "--args", json.dumps({"idempotency_key": "k"}), **env)
        self.assertEqual(self.calls.count("help.publish"), 1, "the held call is made once")
        return done, said

    def test_it_reports_the_hold_with_the_access_that_made_it(self):
        # A tool without business_request is read with the same access; one with it says itself what the Business takes.
        done, said = self.publish(RER_SESSION="manager-1")
        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertEqual(said[1], ["native_approval.reference", {**READ, **APPROVAL}])
        self.assertEqual([said[2][1][key] for key in ("session", "state", "need")], ["manager-1", "working", NEED])
        self.assertIn(APPROVAL["id"], done.stderr)

        self.request = {"tool": "native_approval.reference", "arguments": {"id": APPROVAL["id"]}}
        done, said = self.publish()
        self.assertEqual((done.returncode, self.calls), (3, ["help.publish"]), done.stderr)
        self.assertEqual(said[1], ["native_approval.reference", self.request["arguments"]])
        self.assertEqual(said[-1][1]["session"], "setup-1", "the session open at the Business when the runner named none")

        self.request["arguments"]["id"] = "other"
        done, said = self.publish()
        self.assertEqual((done.returncode, [tool for tool, _ in said]), (3, ["app.access"]))

    def test_a_failure_on_the_way_is_said_plainly(self):
        (self.root / "log.refuse").touch()
        done, said = self.publish(RER_SESSION="manager-1")
        self.assertEqual(done.returncode, 3)
        self.assertNotIn("session.report", [tool for tool, _ in said])
        for words in ("HELD, not refused", "did not go through", "This approval is over."):
            self.assertIn(words, done.stderr)
        left = done.stderr.splitlines()[-1]
        self.assertEqual(json.loads(left[left.index(": {") + 2:]), {**READ, **APPROVAL}, "what is left to pass on")

    def test_an_unconfirmed_hold_leaves_the_separate_decision_and_finish_unsent(self):
        hold = {"name": "help.publish", "arguments": {"idempotency_key": "k", "ask_owner": "A refund."}}
        decision = {"kind": "decision", "class": "pricing", "request_id": "price-17", "action": "Keep the trial?"}
        question = {"business": "session.report", "arguments": {"session": "manager-1", "state": "working", "need": decision}}
        finish = {"business": "session.report", "arguments": {"session": "manager-1", "state": "finished", "words": "Done."}}
        saved = {"status": 500, "code": "session_report_committed", "reported_at": "2026-12-26T02:19:44Z"}
        for status, out, err, recorded in [
                (1, json.dumps(saved), "", True),
                (1, "notice", json.dumps({"error": {"code": -32603, "data": saved}}), True),
                (1, "", "connection reset", False),
                (0, json.dumps({"reported_at": saved["reported_at"], "need": NEED, "owner_mail": {"state": "not_waiting"}}), "", True),
                (0, json.dumps({"session": "manager-2", "need": NEED}), "", False),
                (0, json.dumps({"need": {"kind": "company_review"}}), "", False),
                (0, json.dumps({"reported_at": saved["reported_at"], "need": decision}), "", True)]:
            with self.subTest(out=out, err=err):
                (self.root / "log.reply").write_text(json.dumps([status, out, err]))
                done, said = self.run_door("batch", rows=[hold, question, finish], RER_SESSION="manager-1")
                self.assertEqual(done.returncode, 3, done.stderr)
                self.assertEqual(self.calls.count("help.publish"), 1)
                self.assertEqual([args.get("need") for tool, args in said if tool == "session.report"], [NEED])
                self.assertIn(decision, [json.loads(line) for line in done.stdout.splitlines() if line.startswith("{")])
                self.assertNotIn(NEED["page"], done.stderr, "no second copy of the held ask to file")
                self.assertEqual(saved["reported_at"] in done.stderr, recorded)

    def test_an_owner_who_wants_no_mail_gets_none_by_a_refusal_or_an_hour(self):
        hold = {"name": "help.publish", "no_mail": True, "arguments": {"idempotency_key": "k", "ask_owner": "A thank-you."}}
        refused = {"status": "refused", "code": "session_report_invalid", "path": "need.no_mail"}
        (self.root / "log.reply").write_text(json.dumps([1, json.dumps(refused), ""]))
        done, said = self.run_door("batch", rows=[hold], RER_SESSION="manager-1")
        # Asked quietly at once, and never again without it: the ask is not even handed on.
        self.assertEqual([args["need"] for tool, args in said if tool == "session.report"], [{**NEED, "no_mail": True}])
        self.assertIn(APPROVAL["url"], done.stderr)
        self.assertNotIn(NEED["page"], done.stderr)

        def report(**need):
            return {"business": "session.report", "arguments": {"session": "manager-1", "state": "working", "need": need}}
        alert = report(kind="cannot_wait", request_id="desk-1", no_mail=True)
        ordinary = report(kind="decision", request_id="price-17", action="Keep the trial?")
        self.assertNotIn("leave that out", self.run_door("batch", rows=[alert])[0].stdout)
        self.assertIn("mend what it names, or leave that out", self.run_door("batch", rows=[ordinary])[0].stdout)

        timed = {**hold, "arguments": {**hold["arguments"], "runs_out_at": "2027-01-21T21:00:00Z"}}
        for row in (timed, {**ordinary, "no_mail": True}, report(kind="decision", no_mail=True, runs_out_at="2027-01-21T21:00:00Z")):
            with self.subTest(row=row):
                done, said = self.run_door("batch", rows=[row])
                self.assertEqual((done.returncode, self.calls, said), (2, [], []), done.stderr)

    def test_another_session_can_use_the_last_case_and_its_time(self):
        self.cases = [{"case": letter * 64, "closed": None, "at": i * 1000, "at_iso": f"1970-01-01T00:00:0{i}Z"}
                      for i, letter in enumerate("aba")]
        rows = [{"forms": ["help.read"]}] + [{"name": "help.read", "arguments": {"index": i}} for i in range(3)]
        done, _ = self.run_door("batch", "--scopes", "cases:read", rows=rows)
        self.assertEqual(done.returncode, 0, done.stderr)
        form, *answers = [json.loads(line) for line in done.stdout.splitlines() if line.startswith("{")]
        self.assertEqual(answers, self.cases)
        self.assertEqual(form["scope"], "cases:read")

    def test_a_batch_reports_only_what_the_tool_took(self):
        report = {"business": "session.report", "arguments": {"session": "manager-1", "state": "finished", "words": "Left it."}}
        asked, unasked = ({"name": "help.publish", "arguments": {"idempotency_key": "k", **more}} for more in ({"ask_owner": "A refund."}, {}))
        question = {"business": "session.report", "arguments": {"session": "manager-1", "state": "working", "need": NEED}}
        for given, reported, code in (([asked, report], True, 3), ([unasked, report], False, 3),
                                      ([asked, {"name": "help.refuse", "arguments": {}}, report], False, 1),
                                      ([report], True, 0), ([question, report], False, 1)):
            if question in given:
                (self.root / "log.reply").write_text(json.dumps([1, '{"message":"Question was refused."}', ""]))
            done, said = self.run_door("batch", rows=given)
            self.assertEqual(done.returncode, code, done.stdout + done.stderr)
            self.assertEqual(["session.report", report["arguments"]] in said, reported)
            if all("business" in row for row in given):
                self.assertEqual(said, [["session.report", given[0]["arguments"]]])

        # The owner can put it away before the receipt returns, even after Today counted it.
        for state in ("not_waiting", "today_only"):
            away = {"need": NEED, "owner_mail": {"state": state}, "put_away": {"at": "2027-01-21T12:00:00Z"}}
            (self.root / "log.reply").write_text(json.dumps([0, json.dumps(away), ""]))
            done, said = self.run_door("batch", rows=[asked, report], RER_SESSION="manager-1")
            self.assertEqual(done.returncode, 3, done.stderr)
            self.assertEqual(self.calls.count("help.publish"), 1)
            self.assertEqual([args.get("need") for tool, args in said if tool == "session.report"], [NEED, None])
            self.assertEqual(said[-1], ["session.report", report["arguments"]])


if __name__ == "__main__":
    unittest.main()
