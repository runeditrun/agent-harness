"""A call the door holds for the owner reaches their Today, whichever way the tool describes it."""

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
                params = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["params"]
                key, access, status = params["arguments"].get("idempotency_key"), self.headers["Authorization"], 200
                test.calls.append(params["name"])
                if params["name"] == "help.refuse":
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

    def publish(self, **env):
        self.calls.clear()
        (self.root / "log").unlink(missing_ok=True)
        done = subprocess.run([sys.executable, "-I", str(DOOR_CALL), "help", "call", "help.publish", "--scopes", "help.publish",
                               "--args", json.dumps({"idempotency_key": "k"})], capture_output=True, text=True, timeout=60,
                              env={"PATH": f"{self.root}:{os.environ['PATH']}", "HOME": str(self.root), **env})
        self.assertEqual(self.calls.count("help.publish"), 1, "the held call is made once")
        return done, [json.loads(line) for line in (self.root / "log").read_text().splitlines()]

    def test_it_reaches_today_with_the_access_that_made_it(self):
        # A tool without business_request is read with the same access; one with it says itself what the Business takes.
        done, said = self.publish(RER_SESSION="manager-1")
        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertEqual(said[1], ["native_approval.reference", {**READ, **APPROVAL}])
        self.assertEqual([said[2][1][key] for key in ("session", "state", "need")], ["manager-1", "working", NEED])
        self.assertIn("HELD, not refused", done.stderr)
        self.assertIn("stands on the owner's Today", done.stderr)

        self.request = {"tool": "native_approval.reference", "arguments": {"id": "as given"}}
        done, said = self.publish()
        self.assertEqual((done.returncode, self.calls), (3, ["help.publish"]), done.stderr)
        self.assertEqual(said[1], ["native_approval.reference", {"id": "as given"}])
        self.assertEqual(said[-1][1]["session"], "setup-1", "the session open at the Business when the runner named none")

    def test_a_failure_on_the_way_is_said_plainly(self):
        (self.root / "log.refuse").touch()
        done, said = self.publish(RER_SESSION="manager-1")
        self.assertEqual(done.returncode, 3)
        self.assertNotIn("session.report", [tool for tool, _ in said])
        for words in ("HELD, not refused", "did not go through", "This approval is over."):
            self.assertIn(words, done.stderr)
        left = done.stderr.splitlines()[-1]
        self.assertEqual(json.loads(left[left.index(": {") + 2:]), {**READ, **APPROVAL}, "what is left to pass on")
        self.assertNotIn("stands on the owner's Today", done.stderr)

    def test_a_batch_reports_only_what_the_tool_took(self):
        report = {"business": "session.report", "arguments": {"session": "manager-1", "state": "finished", "words": "Left it."}}
        asked, unasked = ({"name": "help.publish", "arguments": {"idempotency_key": "k", **more}} for more in ({"ask_owner": "A refund."}, {}))
        for given, reported, code in (([asked, report], True, 3), ([unasked, report], False, 3),
                                      ([asked, {"name": "help.refuse", "arguments": {}}, report], False, 1)):
            (self.root / "log").unlink(missing_ok=True)
            done = subprocess.run([sys.executable, "-I", str(DOOR_CALL), "help", "batch"], input="\n".join(map(json.dumps, given)),
                                  capture_output=True, text=True, timeout=60, env={"PATH": f"{self.root}:{os.environ['PATH']}", "HOME": str(self.root)})
            self.assertEqual(done.returncode, code, done.stdout + done.stderr)
            said = [json.loads(line) for line in (self.root / "log").read_text().splitlines()]
            self.assertEqual(["session.report", report["arguments"]] in said, reported)


if __name__ == "__main__":
    unittest.main()
