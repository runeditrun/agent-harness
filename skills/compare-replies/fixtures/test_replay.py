"""Replay across CLI invocations against a small HappyToHelp door on this computer, with a stand-in for the model session."""
import http.server
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

COMMAND = Path(__file__).resolve().parents[1] / "replay.py"
# Fictional: three questions about made-up teapots and what the people of the made-up shop answered.
QUESTIONS = {f"m{n}": {"message_id": f"m{n}", "conversation_id": f"c{n}", "created_at": 1790000000000 + n, "subject": "Teapot", "words": words, "real": real}
             for n, (words, real) in enumerate([("Where is it?", "REAL-0 it left today"), ("Refund me", "REAL-1 no"), ("Thanks", None)])}

# The session: it shows what it was given and where it ran. A session that was given tools must be refused.
SESSION = """#!%s
import json, os, sys
given = sys.stdin.read()
open(os.environ["SEEN"], "a").write(json.dumps({"given": given, "folder": os.listdir("."), "args": sys.argv[1:], "memory": os.environ.get("CLAUDE_CODE_DISABLE_AUTO_MEMORY")}) + "\\n")
plain = sys.argv[1:] == ["plain"]
items = json.loads(given.splitlines()[-1] if plain else given).get("items")
answer = {"verdicts": [{"n": item["n"], "verdict": "wrong", "why": "It says something else."} for item in items]} if items else {"would": "reply", "reply": "Mine", "action": "", "needs": ""}
if items and os.environ.get("MISSING"):
    answer["verdicts"].pop()
if not items and os.environ.get("WOULD"):
    answer["would"] = os.environ["WOULD"]
if plain:
    print(json.dumps(answer))
    sys.exit()
tools = json.loads(os.environ.get("TOOLS", "[]")) if os.environ.get("TOOLS_ON", "") in given else []
if "BEFORE" in os.environ:
    print(os.environ["BEFORE"])
print(json.dumps({"type": "system", "subtype": "init", "tools": tools, "mcp_servers": json.loads(os.environ.get("MCP", "[]"))}))
metrics = {"usage": {"input_tokens": 10, "output_tokens": 5}, "total_cost_usd": 0.01}
if "METRICS" in os.environ and os.environ.get("METRICS_ON", "") in given:
    metrics = json.loads(os.environ["METRICS"])
print(json.dumps({"type": "result", "result": json.dumps(answer), **metrics}))
if "AFTER" in os.environ:
    print(os.environ["AFTER"])
"""


def complete(data):
    return {"resultType": "complete", "isError": False, "structuredContent": data}


def held(reply):
    problem = {"code": "approval_required", "approval": {"id": "REAL-approval"}}
    return reply | {"result": {"isError": True, "content": [], "_meta": {"com.runeditrun/error": problem}}}


class Door(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        call = request["params"]
        name, args, kept = call["name"].rsplit(".", 1)[1], call["arguments"], self.server.kept
        out = {key for key, value in kept.items() if value.get("propose", {}).get("would") == "left_out"}
        rows = [row for key, row in self.server.questions.items() if (key in out if args.get("view") == "left_out" else key not in out and (args.get("view") in ("to_compare", "looked")) == (key in kept))]
        self.server.calls.append((name, args))
        target = (name, args.get("message_id", args.get("page")))
        if name != "read":
            if target not in self.server.replies or target in self.server.persisted:
                kept.setdefault(args["message_id"], {})[name] = args
            result = {"recorded": {key: args[key] for key in ("id", "message_id")}}
        elif "message_id" in args:
            row = self.server.questions[args["message_id"]]
            result = {"turn": {"subject": row["subject"], "created_at": row["created_at"], "known": {"earlier_answers": [], "articles": []},
                               "messages": [{"from": "customer", "content": row["words"], "created_at": row["created_at"], "attachments": 0}]}}
        elif args["view"] in ("not_looked", "left_out", "looked"):
            result = {"turns": [{key: row[key] for key in ("message_id", "conversation_id", "created_at")} | {"requester": {"email": row["message_id"] + "@Studio.example"}} for row in rows]}
        else:
            result = {"turns": [{"message_id": row["message_id"], "conversation_id": row["conversation_id"], "customer": row["words"], "manager": kept[row["message_id"]]["propose"] | {"action": ""},
                                 "actual": {"reply": {"text": row["real"]}}} for row in rows if row["real"] and "compare" not in kept[row["message_id"]]]}
        if "turns" in result:
            result |= {"totals": {"turns": len(self.server.questions), "looked_at": len(kept)}, "next_page": None, "page_url": "http://desk.example/page"}
            if args["view"] == "to_compare" and self.server.pages:
                result.update(self.server.pages[args["page"] - 1])
        reply = {"jsonrpc": "2.0", "id": request["id"], "result": complete(result)}
        status = 200
        if target in self.server.replies:
            status, change = self.server.replies[target]
            reply = change(reply)
            if reply is None:  # Drop the connection after receiving the call.
                return
        body = reply if isinstance(reply, bytes) else json.dumps(reply).encode()
        if self.server.kind == "text/event-stream":
            body = b'data: {"jsonrpc":"2.0","method":"notifications/progress"}\n\ndata: ' + body + b'\n\n'
        self.send_response(status)
        self.send_header("Content-Type", self.server.kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class OneReplay(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.company, tools = Path(folder.name), Path(folder.name) / "bin"
        tools.mkdir()
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Door)
        self.server.kind = "application/json"
        self.server.questions = QUESTIONS.copy()
        self.server.kept = {}
        self.server.persisted = set()  # Save even when the response is lost.
        self.server.calls, self.server.pages, self.server.replies = [], [], {}
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        access = json.dumps({"access_token": "t", "resource": f"http://127.0.0.1:{self.server.server_port}/mcp"})
        rer = f"""#!/bin/sh
case "$*" in *conversations.draft*) test -z "$DENY_DRAFT" || exit 1;; esac
echo '{access}'
"""
        for name, text in (("rer", rer), ("claude", SESSION % sys.executable)):
            (tools / name).write_text(text)
            (tools / name).chmod(0o755)
        self.env = {"PATH": f"{tools}:{os.environ.get('PATH', '/usr/bin:/bin')}", "HOME": folder.name, "TMPDIR": folder.name, "SEEN": str(self.company / "seen")}

    def run_step(self, *args, **more):
        return subprocess.run([sys.executable, "-I", str(COMMAND), *args], cwd=self.company, env=self.env | more, capture_output=True, text=True, timeout=60)

    def test_answers_are_written_without_the_real_ones_and_then_compared(self):
        self.assertEqual(self.run_step("write", "--all", TOOLS='["Bash"]').returncode, 1)
        self.assertEqual(self.server.kept, {}, "a session with tools could have read the real answer")
        (self.company / "seen").unlink()
        done = self.run_step("write", "--sample", "2")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(self.server.kept), 2)
        self.assertEqual(self.run_step("write", "--all").returncode, 0)
        seen = [json.loads(line) for line in (self.company / "seen").read_text().splitlines()]
        self.assertEqual(len(seen), 3, "what is recorded is not written twice")
        for session in seen:
            self.assertNotIn("REAL-", session["given"])
            self.assertEqual((session["folder"], session["memory"], session["args"][session["args"].index("--tools") + 1]), ([], "1", ""))
        done = self.run_step("compare")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([self.server.kept[key]["compare"]["verdict"] for key in ("m0", "m1")], ["wrong", "wrong"])
        self.assertNotIn("compare", self.server.kept["m2"], "nobody answered, so there is nothing to compare")
        self.assertIn("http://desk.example/page", done.stdout)
        self.assertIn("2 verdicts recorded", done.stdout)
        self.assertEqual(self.state()["chosen"], ["m0", "m2"])
        self.assertEqual(self.state()["runs"][-1]["done"], 2)
        self.assertNotIn("All 3 messages", done.stdout)
        self.assertNotIn("REAL-", done.stdout + (self.company / "work/replay/state.json").read_text())

    def state(self):
        return json.loads((self.company / "work/replay/state.json").read_text())

    def fresh_company(self):
        # Independent response cases need independent histories as well as a fresh listing.
        self.company = Path(tempfile.mkdtemp(dir=self.env["HOME"]))
        self.env["SEEN"] = str(self.company / "seen")
        self.server.kept.clear()

    def prepare_compare(self):
        self.server.kept = {mid: {"propose": {"would": "reply", "reply": "Mine"}} for mid in self.server.questions}

    def check_incomplete(self, confirmed, calls, reason, *options, **env):
        self.server.calls.clear()
        run = self.run_step("compare", *options, **env)
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertIn(f"{confirmed} verdicts recorded", run.stdout)
        self.assertIn(reason, run.stderr.lower())
        self.assertIn("coverage", run.stderr)
        self.assertNotIn("again", run.stderr)
        self.assertNotIn("waits for the owner", run.stderr)
        self.assertNotIn("All 3 messages", run.stdout)
        self.assertCountEqual([args["message_id"] for name, args in self.server.calls if name == "compare"], calls)
        state = self.state()
        self.assertEqual(state["runs"][-1]["done"], confirmed)
        self.assertNotIn("REAL-", run.stdout + run.stderr + json.dumps(state))
        return run

    def test_refusal_after_save_keeps_the_first_receipt_and_usage(self):
        self.prepare_compare()
        self.server.replies["compare", "m1"] = (200, lambda r: r | {"result": {"isError": True, "content": [{"text": "REAL-refusal"}]}})
        run = self.check_incomplete(1, ["m0", "m1"], "refused")
        self.assertIn("15 tokens", run.stdout)
        self.assertIn("compare", self.server.kept["m0"])
        self.assertNotIn("compare", self.server.kept["m1"])

    def test_matching_receipt_cannot_rescue_an_invalid_response(self):
        for bad, change in [
            ("wrong id", lambda r: r | {"id": r["id"] + 1}),
            ("ambiguous id", lambda r: b'{"id":99,' + json.dumps(r).encode()[1:]),
            ("invalid JSON number", lambda r: b'{"extra":NaN,' + json.dumps(r).encode()[1:]),
            ("incomplete", lambda r: r | {"result": r["result"] | {"resultType": "incomplete"}}),
            ("no id", lambda r: {"jsonrpc": "2.0", "result": r["result"]}),
            ("boolean id", lambda r: r | {"id": True}),
            ("string id", lambda r: r | {"id": str(r["id"])}),
            ("version", lambda r: r | {"jsonrpc": "1.0"}),
            ("no resultType", lambda r: r | {"result": {"isError": False, "structuredContent": r["result"]["structuredContent"]}}),
            ("no flag", lambda r: r | {"result": {"resultType": "complete", "structuredContent": r["result"]["structuredContent"]}}),
            ("numeric flag", lambda r: r | {"result": r["result"] | {"isError": 0}}),
            ("error with receipt", lambda r: r | {"result": r["result"] | {"isError": True}}),
            ("hold with receipt", lambda r: r | {"result": r["result"] | {"isError": True, "_meta": {
                "com.runeditrun/error": {"code": "approval_required", "approval": {"id": "REAL-held"}}}}}),
            ("mixed", lambda r: r | {"error": {"code": -32602, "message": "REAL-params"}}),
            ("bad metadata", lambda r: r | {"result": r["result"] | {"_meta": ["REAL-meta"]}}),
        ]:
            with self.subTest(bad=bad):
                self.fresh_company()
                self.prepare_compare()
                self.server.replies["compare", "m1"] = (200, change)
                run = self.check_incomplete(1, ["m0", "m1"], "uncertain")
                self.assertNotIn("refused", run.stderr)
                self.assertNotIn("held", run.stderr)
                self.assertIn("15 tokens", run.stdout)

    def test_complete_event_stream_and_unexpected_content_type(self):
        self.prepare_compare()
        self.server.kind = "text/plain"
        self.check_incomplete(0, [], "uncertain")
        self.assertFalse((self.company / "seen").exists())
        self.server.kind = "text/event-stream"
        self.server.replies["compare", "m0"] = (200, lambda r: b'\n\ndata: '.join([json.dumps(r).encode()] * 2))
        self.check_incomplete(0, ["m0"], "uncertain")
        self.server.replies["compare", "m0"] = (200, lambda r: b'{"jsonrpc":"2.0","method":"progress","error":{}}\n\ndata: ' + json.dumps(r).encode())
        self.assertNotIn("compare", self.server.kept["m0"])
        self.check_incomplete(0, ["m0"], "uncertain", "--reviewed", "2:1")
        self.assertNotIn("compare", self.server.kept["m0"])
        self.server.replies.clear()
        run = self.run_step("compare", "--reviewed", "2:1", "--reviewed", "3:1")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.state()["runs"][-1]["done"], 2)

    def test_comparison_reads_require_the_same_complete_response_before_judging(self):
        self.prepare_compare()
        self.server.pages = [{"next_page": 2}, {"turns": []}]
        for target in [("read", 2), ("read", "m1")]:
            for change in [lambda r: r | {"id": None},
                           lambda r: r | {"result": r["result"] | {"resultType": "incomplete"}},
                           lambda r: r | {"result": r["result"] | {"isError": None}},
                           lambda r: r | {"result": r["result"] | {"_meta": "REAL-bad"}}]:
                with self.subTest(target=target, change=change):
                    self.server.replies = {target: (200, change)}
                    self.check_incomplete(0, [], "uncertain")
                    self.assertFalse((self.company / "seen").exists())
                    self.assertEqual(len(self.server.calls), 2 if target == ("read", 2) else 4)

    def test_transport_and_rpc_failures_are_not_all_refusals(self):
        def rpc(code):
            return lambda r: {"jsonrpc": "2.0", "id": r["id"], "error": {"code": code, "message": "REAL-error"}}

        for status, change, reason in [
            (200, lambda r: None, "uncertain"),
            (202, lambda r: r, "uncertain"), (307, lambda r: r, "uncertain"),
            (401, lambda r: r, "refused"), (403, lambda r: r, "refused"), (408, lambda r: r, "uncertain"),
            (409, lambda r: r, "uncertain"), (429, lambda r: r, "uncertain"), (502, lambda r: r, "uncertain"),
            (200, lambda r: b'{"REAL-cut-off', "uncertain"), (200, lambda r: {}, "uncertain"),
            (200, rpc(-32602), "refused"), (200, rpc(-32603), "uncertain"),
            (200, rpc(-32000), "uncertain"), (200, rpc("REAL-code"), "uncertain"),
        ]:
            with self.subTest(status=status, change=change):
                self.fresh_company()
                self.prepare_compare()
                self.server.replies["compare", "m0"] = (status, change)
                run = self.check_incomplete(0, ["m0"], reason)
                self.assertNotIn("refused" if reason == "uncertain" else "uncertain", run.stderr)
                self.assertNotIn("curl", run.stderr)

    def test_nothing_to_compare_requires_an_unambiguous_refusal(self):
        result = {"resultType": "complete", "isError": True, "content": [{"type": "text", "text": "REAL-details"}],
                  "_meta": {"com.runeditrun/error": {"code": "nothing_to_compare"}}}
        for change in [{}, {"isError": False}, {"isError": 1}, {"resultType": "incomplete"},
                       {"structuredContent": {"recorded": {"id": "c1", "message_id": "m1"}}}]:
            with self.subTest(change=change):
                self.fresh_company()
                self.prepare_compare()
                self.server.replies["compare", "m1"] = (200, lambda r: r | {"result": result | change})
                run = self.check_incomplete(1, ["m0", "m1"], "uncertain" if change else "refused")
                self.assertNotIn("refused" if change else "uncertain", run.stderr)

    def test_held_and_service_errors_are_distinct_and_do_not_expose_text(self):
        for problem, reason in [
            ({"code": "approval_required", "approval": {"id": "REAL-approval"}}, "held"),
            ({"code": "internal_error"}, "uncertain"), ({"code": "timeout"}, "uncertain"),
            ({"code": "policy_denied"}, "refused"), ("REAL-malformed", "uncertain"),
        ]:
            with self.subTest(problem=problem):
                self.fresh_company()
                self.prepare_compare()
                result = {"isError": True, "content": [{"text": "REAL-details"}], "_meta": {"com.runeditrun/error": problem}}
                self.server.replies["compare", "m1"] = (200, lambda r: r | {"result": result})
                run = self.check_incomplete(1, ["m0", "m1"], reason)
                if reason != "refused":
                    self.assertNotIn("refused", run.stderr)
                if reason == "held":
                    self.assertNotIn("uncertain", run.stderr)

    def test_uncertain_is_neither_a_receipt_nor_a_refusal(self):
        for status, result in [(200, {}), (200, complete({})), (503, {"isError": True})] + [
            (200, complete({"recorded": receipt})) for receipt in
            [None, {}, [], {"id": "c0"}, {"message_id": "m0"}, {"id": "c0 ", "message_id": "m0"},
             {"id": "c0", "message_id": "M0"}, {"id": 0, "message_id": "m0"}, {"id": "c0", "message_id": 0}]]:
            with self.subTest(status=status, result=result):
                self.fresh_company()
                self.prepare_compare()
                self.server.replies["compare", "m0"] = (status, lambda r: r | {"result": result})
                run = self.check_incomplete(0, ["m0"], "uncertain")
                self.assertNotIn("refused", run.stderr.lower())
                self.assertIn("15 tokens", run.stdout)

    def test_partial_batch_and_parallel_successes_on_the_same_conversation(self):
        for n in range(3, 11):
            self.server.questions[f"m{n}"] = QUESTIONS["m0"] | {"message_id": f"m{n}"}
        self.prepare_compare()
        self.server.replies["compare", "m1"] = (200, lambda r: r | {"result": complete({"recorded": {"id": "c0", "message_id": "m0"}})})
        run = self.check_incomplete(3, ["m0", "m1", "m9", "m10"], "uncertain")
        self.assertIn("7 selected turns without a confirmed save", run.stdout)
        self.assertIn("30 tokens", run.stdout)

    def test_missing_verdict_does_not_erase_an_earlier_save(self):
        self.prepare_compare()
        self.check_incomplete(1, ["m0"], "verdict", MISSING="1")

    def test_duplicate_across_pages_is_read_judged_and_saved_once(self):
        self.prepare_compare()
        self.server.pages = [{"next_page": 2}, {}]
        self.check_incomplete(2, ["m0", "m1"], "duplicate")
        self.assertEqual([args["message_id"] for name, args in self.server.calls if name == "read" and "message_id" in args], ["m0", "m1"])
        seen = [json.loads(line) for line in (self.company / "seen").read_text().splitlines()]
        self.assertEqual([len(json.loads(session["given"])["items"]) for session in seen], [2])

    def test_conflicting_rows_and_existing_judgments_are_left_alone(self):
        self.prepare_compare()
        self.server.kept["m1"]["propose"]["better"] = "team"
        self.server.pages = [{"next_page": 2}, {"turns": [{"message_id": "m0", "conversation_id": "changed"}]}]
        run = self.check_incomplete(0, [], "conflict")
        self.assertIn("existing judgment", run.stderr)
        self.assertFalse((self.company / "seen").exists())

    def test_existing_service_judgments_and_holds_do_not_reach_the_model(self):
        self.prepare_compare()
        self.server.kept["m0"]["propose"]["comparison"] = {"better": "team", "verdict": "REAL-old"}
        self.server.kept["m1"]["propose"]["would"] = "hold"
        self.check_incomplete(0, [], "existing judgment")
        self.assertEqual(len(self.server.calls), 1)
        self.assertFalse((self.company / "seen").exists())

    def test_context_cannot_change_the_turn_or_override_a_judgment(self):
        self.prepare_compare()
        for fields, reason in [
            ({"conversation_id": "REAL-other"}, "uncertain"), ({"message_id": "m0"}, "uncertain"),
            ({"messages": []}, "uncertain"), ({"messages": [{"id": "m0", "from": "customer", "content": "REAL-other"}]}, "uncertain"),
            ({"manager": {"verdict": "REAL-old"}}, "existing judgment"),
        ]:
            with self.subTest(fields=fields):
                def change(reply):
                    reply["result"]["structuredContent"]["turn"].update(fields)
                    return reply
                self.server.replies["read", "m1"] = (200, change)
                self.check_incomplete(0, [], reason)
                self.assertFalse((self.company / "seen").exists())

    def test_access_failure_is_not_a_save_attempt_or_a_diagnostic_dump(self):
        self.prepare_compare()
        (self.company / "bin/rer").write_text("#!/bin/sh\necho REAL-access >&2\nexit 1\n")
        run = self.check_incomplete(0, [], "access unavailable")
        self.assertIn("no saves attempted", run.stderr)
        self.assertFalse(self.server.calls)

    def test_proposal_write_still_accepts_its_previous_result_shape(self):
        def legacy(reply):
            result = reply["result"]
            del result["resultType"], result["isError"]
            return reply
        self.server.replies = {("read", 1): (200, legacy), ("read", "m1"): (200, legacy), ("propose", "m1"): (200, legacy)}
        run = self.run_step("write", "--sample", "1")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.state()["chosen"], ["m1"])
        self.assertEqual(self.state()["runs"][-1]["done"], 1)
        self.assertEqual([name for name, _ in self.server.calls], ["read", "read", "propose"])

    def check_write(self, reason, *options, answers=2, attempts=("m0", "m1", "m2")):
        self.server.calls.clear()
        run = self.run_step("write", "--all", "--parallel", "1", *options)
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
        self.assertIn(f"{answers} answers recorded", run.stdout)
        self.assertIn(reason, run.stderr)
        self.assertIn("Check HappyToHelp", run.stderr)
        self.assertNotIn("again", run.stdout + run.stderr)
        self.assertNotIn("All 3 messages", run.stdout)
        self.assertCountEqual([args["message_id"] for name, args in self.server.calls if name == "propose"], attempts)
        state = self.state()
        self.assertEqual(state["runs"][-1]["done"], answers)
        self.assertNotIn("REAL-", run.stdout + run.stderr + json.dumps(state))
        return run

    def test_write_counts_only_receipts_for_the_listed_turn_and_keeps_other_answers(self):
        for data in [{}, {"recorded": None}, {"recorded": {}}, {"recorded": {"message_id": "m1"}},
                     {"recorded": {"id": "c0", "message_id": "m1"}}, {"recorded": {"id": "c1", "message_id": "m0"}}]:
            with self.subTest(data=data):
                self.fresh_company()
                self.server.replies["propose", "m1"] = (200, lambda r: r | {"result": complete(data)})
                run = self.check_write("uncertain")
                self.assertEqual(set(self.server.kept), {"m0", "m2"})
                self.assertIn("45 tokens", run.stdout)
                self.assertEqual(self.state()["runs"][-1]["sessions"], 3)

    def test_write_separates_pending_approval_refusal_and_unreliable_responses(self):
        for status, change, reason in [
            (200, held, "held for approval"),
            (200, lambda r: r | {"result": {"isError": True, "content": [{"text": "REAL-refusal"}]}}, "refused"),
            (200, lambda r: None, "uncertain"), (503, lambda r: r, "uncertain"),
            (200, lambda r: r | {"id": True}, "uncertain"),
            (200, lambda r: r | {"result": r["result"] | {"resultType": "incomplete"}}, "uncertain"),
            (200, lambda r: r | {"result": r["result"] | held(r)["result"]}, "uncertain"),
        ]:
            with self.subTest(status=status, reason=reason):
                self.fresh_company()
                self.server.replies["propose", "m1"] = (status, change)
                run = self.check_write(reason)
                for other in {"held", "refused", "uncertain"} - {reason.split()[0]}:
                    self.assertNotIn(other, run.stderr)

    def test_exclusion_needs_its_own_receipt_and_does_not_stop_independent_work(self):
        uncertain = "outcome uncertain (missing or mismatched receipt)"
        for change, reason in [(held, "held for approval"), (lambda r: r | {"result": complete({})}, uncertain),
                               (lambda r: r | {"result": complete({"recorded": {"id": "c2", "message_id": "m2"}})}, uncertain)]:
            with self.subTest(reason=reason):
                self.fresh_company()
                (self.company / "customers.csv").write_text("m0@studio.example")
                self.server.replies["propose", "m1"] = (200, change)
                run = self.check_write("exclusion save " + reason, "--customers", "customers.csv", answers=1)
                self.assertNotIn("refused", run.stderr)
                self.assertIn("1 message is left out by confirmed saves this run", run.stdout)
                self.assertIn("Unconfirmed exclusions: 1", run.stdout)
                self.assertNotIn("2 messages are left out", run.stdout)
                self.assertEqual({mid: value["propose"]["would"] for mid, value in self.server.kept.items()},
                                 {"m0": "reply", "m2": "left_out"})
                self.assertEqual(self.state()["runs"][-1]["sessions"], 1)

    def test_write_rejects_a_changed_context_before_the_model_or_save(self):
        def changed(reply):
            reply["result"]["structuredContent"]["turn"]["conversation_id"] = "REAL-other"
            return reply
        self.server.replies["read", "m1"] = (200, changed)
        self.check_write("context read uncertain", attempts=("m0", "m2"))
        self.assertEqual(self.state()["runs"][-1]["sessions"], 2)

    def test_model_can_propose_a_hold_but_cannot_exclude_a_customer(self):
        run = self.run_step("write", "--sample", "1", WOULD="left_out")
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(self.state()["runs"][-1]["done"], 0)
        self.assertNotIn("propose", [name for name, _ in self.server.calls])
        run = self.run_step("write", WOULD="hold")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.server.kept["m1"]["propose"]["would"], "hold")
        self.assertEqual(self.state()["runs"][-1]["done"], 1)
        self.assertNotIn("held for approval", run.stderr)

    def test_duplicate_or_conflicting_listed_ids_cannot_inflate_the_write_count(self):
        def changed(reply):
            turns = reply["result"]["structuredContent"]["turns"]
            turns.extend([turns[0], turns[1] | {"conversation_id": "REAL-other"}, {"message_id": " ", "conversation_id": "c0"}])
            return reply
        self.server.replies["read", 1] = (200, changed)
        run = self.check_write("conflicting", attempts=("m0", "m2"))
        self.assertIn("duplicate", run.stderr)
        self.assertIn("invalid incoming message ID", run.stderr)

    def test_lost_response_after_persistence_is_still_unconfirmed_on_return(self):
        self.server.persisted.add(("propose", "m1"))
        self.server.replies["propose", "m1"] = (200, lambda r: None)
        run = self.run_step("write", "--sample", "3")
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertIn("draft save outcome uncertain", run.stderr)
        self.assertEqual(len(self.server.kept), 3)
        self.assertCountEqual([args["message_id"] for name, args in self.server.calls if name == "propose"], QUESTIONS)
        self.server.questions["m3"] = QUESTIONS["m1"] | {"message_id": "m3"}
        self.server.calls.clear()
        later = self.run_step("write")
        self.assertEqual(later.returncode, 0, later.stderr)
        self.assertEqual([name for name, _ in self.server.calls], ["read"])
        self.assertEqual([run["done"] for run in self.state()["runs"]], [2, 0])
        self.assertEqual(self.state()["chosen"], list(QUESTIONS))
        self.assertIn("earlier", later.stdout)
        self.assertNotIn("Nothing left", later.stdout)

    def test_later_listing_cannot_settle_an_earlier_save(self):
        self.server.replies["propose", "m1"] = (200, lambda r: r | {"result": complete({})})
        self.check_write("uncertain")
        del self.server.questions["m1"]
        self.server.questions["m3"] = QUESTIONS["m1"] | {"message_id": "m3"}
        self.server.calls.clear()
        later = self.run_step("write", "--all")
        self.assertEqual(later.returncode, 0, later.stderr)
        self.assertEqual([args["message_id"] for name, args in self.server.calls if name == "propose"], ["m3"])
        self.assertEqual([run["done"] for run in self.state()["runs"]], [2, 1])
        self.assertIn("confirmed this run", later.stdout)
        self.assertIn("earlier", later.stdout)

        self.server.replies["compare", "m3"] = (200, held)
        self.check_incomplete(1, ["m0", "m3"], "held for approval")
        # The turn leaves the window without a verdict. The next empty view proves no resolution.
        del self.server.questions["m3"], self.server.kept["m3"]
        self.server.calls.clear()
        later = self.run_step("compare")
        self.assertEqual(later.returncode, 0, later.stderr)
        self.assertEqual([name for name, _ in self.server.calls], ["read"])
        self.assertEqual([run["done"] for run in self.state()["runs"]], [2, 1, 1, 0])
        self.assertIn("earlier", later.stdout)

    def test_changing_totals_without_duplicates_still_warn(self):
        self.prepare_compare()
        self.server.pages = [{"next_page": 2, "page_url": {"text": "REAL-private"}}, {"turns": [], "totals": {"turns": 4, "looked_at": 3}}]
        self.check_incomplete(2, ["m0", "m1"], "totals")

    def test_cyclic_pages_stop_before_judging(self):
        self.prepare_compare()
        self.server.pages = [{"next_page": 1}]
        run = self.run_step("compare")
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertIn("no saves attempted", run.stderr)
        self.assertEqual(len(self.server.calls), 1)
        self.assertEqual(self.state()["runs"][-1]["done"], 0)
        self.assertFalse((self.company / "seen").exists())

    def test_empty_view_does_not_prove_coverage(self):
        self.prepare_compare()
        self.server.pages = [{"turns": [], "totals": {"turns": 3, "looked_at": 3, "to_compare": 1}}]
        run = self.check_incomplete(0, [], "totals")
        self.assertNotIn("Nothing left", run.stdout)
        self.assertFalse((self.company / "seen").exists())

    def test_changed_list_shows_the_gap_until_explicit_selection(self):
        listed = self.company / "active.txt"
        write = ("write", "--customers", "active.txt")
        listed.write_text("m0@studio.example")
        first = self.run_step(*write)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(self.state()["chosen"], ["m0"])
        self.assertEqual(self.state()["runs"][-1]["exclusions"], 2)
        listed.write_text("m0@studio.example m1@studio.example m2@studio.example")
        self.server.calls.clear()
        later = self.run_step(*write)
        self.assertEqual(later.returncode, 0, later.stderr)
        self.assertIn("Saved sample", later.stdout)
        self.assertIn("2 eligible, 0 selected, 2 outside the sample", later.stdout)
        self.assertIn("Eligible turns listed as left out before this run: 2", later.stdout)
        self.assertIn("Selection gap", later.stderr)
        self.assertIn("--customers FILE --sample N", later.stdout)
        self.assertFalse(any(name != "read" or "message_id" in args for name, args in self.server.calls))
        self.assertEqual(self.state()["chosen"], ["m0"])
        self.assertEqual(self.state()["runs"][-1]["sessions"], 0)

        one = self.run_step(*write, "--sample", "1", WOULD="hold")
        self.assertEqual(one.returncode, 0, one.stderr)
        self.assertIn("2 eligible, 1 selected, 1 outside the sample", one.stdout)
        self.assertEqual(self.state()["runs"][-1]["left_out_outside_sample"], 1)
        self.assertEqual(self.state()["chosen"], ["m2"])
        self.assertEqual(self.server.kept["m2"]["propose"]["would"], "hold")
        self.assertEqual(self.server.kept["m1"]["propose"]["would"], "left_out")
        self.assertNotIn("held for approval", one.stderr)
        rest = self.run_step(*write, "--all")
        self.assertEqual(rest.returncode, 0, rest.stderr)
        self.assertEqual(self.server.kept["m1"]["propose"]["would"], "reply")
        self.assertEqual([args["message_id"] for name, args in self.server.calls if name == "propose"], ["m2", "m1"])
        self.assertEqual(self.state()["chosen"], ["m2"])
        self.assertEqual([r["done"] for r in self.state()["runs"]], [1, 0, 1, 1])

    def test_return_does_not_refill_a_bounded_or_empty_sample(self):
        self.assertEqual(self.run_step("write", "--sample", "0").returncode, 2)
        self.assertFalse(self.server.calls)
        self.assertEqual(self.run_step("write", "--sample", "1").returncode, 0)
        later = self.run_step("write")
        self.assertEqual(later.returncode, 0, later.stderr)
        self.assertIn("2 eligible, 0 selected, 2 outside the sample", later.stdout)
        self.assertEqual(self.state()["chosen"], ["m1"])
        self.assertEqual(self.run_step("write", "--all").returncode, 0)
        self.assertEqual(self.run_step("write", "--sample", "1").returncode, 0)
        self.server.questions["m3"] = QUESTIONS["m0"] | {"message_id": "m3"}
        later = self.run_step("write")
        self.assertIn("1 eligible, 0 selected, 1 outside the sample", later.stdout)
        self.assertEqual(self.state()["chosen"], [])
        self.assertNotIn("m3", self.server.kept)

    def check_no_expansion(self, run):
        self.assertNotRegex(run.stdout + run.stderr, r"--(?:sample|all)\b|\b[0-9]+[.][0-9]+ (?:times|x)\b")

    def test_rules_checked_before_exclusions_and_sample_changes(self):
        (self.company / "active").write_text("m0@studio.example")
        write = ("write", "--customers", "active", "--rules", "rules")
        rules = self.company / "rules"
        for contents in (None, b"REAL-private\xff", b"REAL-private\0"):
            if contents:
                rules.write_bytes(contents)
            run = self.run_step(*write)
            self.assertEqual(run.returncode, 2)
            self.assertNotRegex(run.stderr + run.stdout, "Traceback|REAL-")
            self.assertFalse(self.server.calls)
            self.assertFalse((self.company / "seen").exists())
            self.assertFalse((self.company / "work/replay/state.json").exists())

        rules.write_text("REAL-rule")
        run = self.run_step(*write)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("REAL-rule", " ".join(json.loads((self.company / "seen").read_text())["args"]))
        saved = self.state()
        self.assertEqual((saved["chosen"], saved["runs"][0]["exclusions"]), (["m0"], 2))
        self.assertNotIn("REAL-rule", run.stdout + run.stderr + json.dumps(saved))
        self.server.calls.clear()
        rules.unlink()
        self.assertEqual(self.run_step(*write, "--sample", "1").returncode, 2)
        self.assertEqual(self.state(), saved)
        self.assertFalse(self.server.calls)

    def kill_during_save(self, target, *options):
        received, release = threading.Event(), threading.Event()

        def wait_for_kill(_):
            received.set()
            release.wait(30)
            return None

        self.server.replies[target] = (200, wait_for_kill)
        with subprocess.Popen([sys.executable, "-I", str(COMMAND), *options], cwd=self.company, env=self.env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
            try:
                self.assertTrue(received.wait(15))
            finally:
                process.kill()
                release.set()
                del self.server.replies[target]
            self.assertLess(process.wait(timeout=10), 0)
        [run] = self.state()["runs"]
        self.assertTrue(run["interrupted"])
        self.assertFalse(run["usage_complete"])
        return run

    def test_killed_proposal_stays_blocked_through_disappearance_and_return(self):
        first = self.kill_during_save(("propose", "m1"), "write", "--sample", "1")
        self.assertEqual(first["turns"], [dict(message_id="m1", conversation_id="c1", kind="answer", outcome="in_flight")])
        self.assertEqual((first["sessions"], first["tokens_in"], first["tokens_out"]), (1, 10, 5))
        self.assertFalse(self.server.kept)
        self.server.calls.clear()
        self.assertEqual(self.run_step("write").returncode, 1)
        self.assertEqual([n for n, _ in self.server.calls], ["read"])
        self.assertEqual(self.state()["runs"][-1]["turns"][0]["outcome"], "blocked")
        del self.server.questions["m1"]
        self.assertEqual(self.run_step("write").returncode, 0)
        self.server.questions["m1"] = QUESTIONS["m1"]
        self.assertEqual(self.run_step("write", "--all").returncode, 1)
        self.assertCountEqual([a["message_id"] for n, a in self.server.calls if n == "propose"], ["m0", "m2"])
        self.assertEqual(self.state()["chosen"], ["m1"])
        self.server.calls.clear()
        self.assertEqual(self.run_step("write", "--reviewed", "1").returncode, 2)
        self.assertFalse(self.server.calls)
        self.server.questions["m1"] = QUESTIONS["m1"] | {"conversation_id": "changed"}
        self.assertEqual(self.run_step("write", "--reviewed", "1:1").returncode, 1)
        self.assertFalse(any(n == "propose" for n, _ in self.server.calls))
        self.server.questions["m1"] = QUESTIONS["m1"]
        self.assertNotIn("m1", self.server.kept)
        later = self.run_step("write", "--reviewed", "1:1")
        self.assertEqual(later.returncode, 0, later.stderr)
        self.assertEqual([a["message_id"] for n, a in self.server.calls if n == "propose"], ["m1"])
        self.assertEqual(self.state()["runs"][0], first)
        self.check_no_expansion(later)

    def test_killed_comparison_preserves_receipt_and_unattempted_tail(self):
        self.server.questions["m3"] = QUESTIONS["m0"] | {"message_id": "m3"}
        self.prepare_compare()
        first = self.kill_during_save(("compare", "m1"), "compare", "--writer", "claude plain")
        self.assertEqual([(t["message_id"], t["outcome"]) for t in first["turns"]],
                         [("m0", "confirmed"), ("m1", "in_flight"), ("m3", "not_attempted")])
        self.assertEqual(first["sessions"], 1)
        self.assertIsNone(first["usd_at_api_prices"])
        self.server.calls.clear()
        later = self.run_step("compare")
        self.assertEqual(later.returncode, 1)
        self.assertEqual([a["message_id"] for n, a in self.server.calls if n == "compare"], ["m3"])
        previous, current = self.state()["runs"]
        self.assertEqual(previous, first)
        self.assertEqual((current["selected"], current["done"], current["saves_attempted"]), (2, 1, 1))
        for private in ("REAL-", "It says something else", "Mine", "Where is it?", "idempotency_key"):
            self.assertNotIn(private, json.dumps(self.state()) + later.stdout + later.stderr)

    def test_original_listing_after_kill_does_not_repeat_the_confirmed_save(self):
        for step, name in (("write", "propose"), ("compare", "compare")):
            with self.subTest(step=step):
                self.fresh_company()
                self.server.calls.clear()
                self.server.questions = {mid: QUESTIONS[mid] for mid in ("m0", "m1")}
                if step == "compare":
                    self.prepare_compare()
                options = (step, "--parallel", "1")
                first = self.kill_during_save((name, "m1"), *options)
                self.assertEqual([t["outcome"] for t in first["turns"]], ["confirmed", "in_flight"])
                # Serve the original page again, leaving the CLI's history intact.
                if step == "compare":
                    self.prepare_compare()
                else:
                    self.server.kept.clear()
                start = len(self.server.calls)
                later = self.run_step(*options)
                self.assertEqual(later.returncode, 1, later.stderr)
                self.assertIn("1:1", later.stderr)
                self.assertTrue(all(n == "read" and "message_id" not in a for n, a in self.server.calls[start:]))
                blocked = self.state()["runs"][-1]
                self.assertEqual([t["outcome"] for t in blocked["turns"]], ["blocked", "blocked"])
                self.assertEqual((blocked["sessions"], blocked["saves_attempted"], blocked["done"], blocked["unconfirmed"]),
                                 (0, 0, 0, 2))

                later = self.run_step(*options, "--reviewed", "1:2")
                self.assertEqual(later.returncode, 1, later.stderr)
                saves = [a for n, a in self.server.calls if n == name]
                self.assertEqual([a["message_id"] for a in saves], ["m0", "m1", "m1"])
                self.assertEqual(len({a["idempotency_key"] for a in saves}), 3)
                self.assertEqual([a["message_id"] for n, a in self.server.calls[start:] if n == "read" and "message_id" in a], ["m1"])
                previous, skipped, current = self.state()["runs"]
                self.assertEqual((previous, skipped), (first, blocked))
                self.assertEqual((current["sessions"], current["saves_attempted"], current["done"], current["unconfirmed"]),
                                 (1, 1, 1, 1))
                self.assertIn("interrupted", later.stdout)
                self.check_no_expansion(later)

    def test_confirmed_exclusion_does_not_repeat_or_stop_new_work(self):
        self.server.questions = {"m0": QUESTIONS["m0"]}
        (self.company / "active").write_text("m1@studio.example")
        options = ("write", "--customers", "active", "--all")
        self.assertEqual(self.run_step(*options).returncode, 0)
        first = self.state()["runs"][0]
        self.server.kept.clear()
        self.server.calls.clear()
        # Without the customer list a stale not_looked page would now propose an answer.
        self.assertEqual(self.run_step("write", "--all").returncode, 1)
        self.assertTrue(all(n == "read" and "message_id" not in a for n, a in self.server.calls))
        self.server.questions["m1"] = QUESTIONS["m1"] | {"conversation_id": "c0"}
        later = self.run_step(*options)
        self.assertEqual(later.returncode, 1, later.stderr)
        self.assertIn("1:1 confirmed", later.stderr)
        self.assertEqual([a["message_id"] for n, a in self.server.calls if n == "propose"], ["m1"])
        original, skipped, current = self.state()["runs"]
        self.assertEqual(skipped["turns"][0]["outcome"], "blocked")
        self.assertEqual(original, first)
        self.assertEqual((current["sessions"], current["done"], current["unconfirmed"]), (1, 1, 0))
        self.assertEqual((current["exclusions_attempted"], current["exclusions"], current["unconfirmed_exclusions"]), (0, 0, 1))
        self.check_no_expansion(later)
        revised = self.run_step(*options, "--revise", "1:1")
        self.assertEqual(revised.returncode, 0, revised.stderr)
        self.assertEqual(self.state()["runs"][-1]["exclusions"], 1)

    def test_revision_is_specific_to_the_receipt_operation_and_conversation(self):
        self.server.questions = {"m0": QUESTIONS["m0"]}
        self.assertEqual(self.run_step("write", WOULD="hold").returncode, 0)
        first = self.state()["runs"][0]
        self.server.calls.clear()
        self.assertEqual(self.run_step("write", "--reviewed", "1:1").returncode, 2)
        self.assertEqual(self.run_step("write", "--revise", "1").returncode, 2)
        self.assertFalse(self.server.calls)
        revise = ("write", "--revise", "1:1")
        (self.company / "active").write_text("m1@studio.example")
        self.assertEqual(self.run_step(*revise, "--customers", "active").returncode, 1)
        self.server.kept.clear()
        self.server.questions["m0"] = QUESTIONS["m0"] | {"conversation_id": "changed"}
        self.assertEqual(self.run_step(*revise).returncode, 1)
        self.server.questions["m0"] = QUESTIONS["m0"]
        self.assertEqual(self.run_step("write", "--sample", "1").returncode, 1)
        self.assertTrue(all(n == "read" and "message_id" not in a for n, a in self.server.calls))
        revised = self.run_step(*revise)
        self.assertEqual(revised.returncode, 0, revised.stderr)
        self.assertEqual(self.state()["runs"][-1]["revise"], ["1:1"])
        self.server.kept.clear()
        later = self.run_step(*revise)
        self.assertEqual(later.returncode, 1, later.stderr)
        self.assertIn("5:1 confirmed", later.stderr)
        self.assertEqual([a["message_id"] for n, a in self.server.calls if n == "propose"], ["m0"])
        self.assertEqual(self.state()["runs"][0], first)

    def test_comparison_does_not_clear_or_replace_the_answer_reference(self):
        self.server.questions = {"m0": QUESTIONS["m0"]}
        self.assertEqual(self.run_step("write").returncode, 0)
        self.assertEqual(self.run_step("compare").returncode, 0)
        self.server.kept.clear()
        self.server.calls.clear()
        self.assertEqual(self.run_step("write").returncode, 1)
        self.assertEqual(self.run_step("write", "--revise", "2:1").returncode, 1)
        self.assertTrue(all(n == "read" and "message_id" not in a for n, a in self.server.calls))
        self.assertEqual(self.run_step("write", "--revise", "1:1").returncode, 0)
        self.assertEqual([a["message_id"] for n, a in self.server.calls if n == "propose"], ["m0"])

    def test_revision_can_be_held_and_review_cannot_replace_a_receipt(self):
        self.server.questions = {"m0": QUESTIONS["m0"]}
        self.assertEqual(self.run_step("write").returncode, 0)
        self.assertEqual(self.run_step("compare").returncode, 0)
        self.prepare_compare()
        self.server.replies["compare", "m0"] = (200, held)
        revise = ("--revise", "2:1")
        self.check_incomplete(0, ["m0"], "held for approval", *revise)
        self.server.replies.clear()
        self.check_incomplete(0, [], "held", *revise)
        self.check_incomplete(0, [], "confirmed", "--reviewed", "3:1")
        self.server.calls.clear()
        self.assertEqual(self.run_step("compare", "--revise", "3:1").returncode, 2)
        self.assertFalse(self.server.calls)
        later = self.run_step("compare", *revise, "--reviewed", "3:1")
        self.assertEqual(later.returncode, 0, later.stderr)
        self.assertEqual(self.state()["runs"][2]["turns"][0]["outcome"], "held")
        self.assertIn("3:1 comparison save: held", later.stdout)

    def test_review_does_not_change_the_kind_of_held_save(self):
        for before, after in (("answer", "exclusion"), ("exclusion", "answer"),
                              ("answer", "comparison"), ("comparison", "answer")):
            with self.subTest(before=before, after=after):
                self.fresh_company()
                self.server.questions = {"m0": QUESTIONS["m0"]}
                (self.company / "active").write_text("m1@studio.example")
                options = {"answer": ("write", "--all"), "exclusion": ("write", "--customers", "active"),
                           "comparison": ("compare",)}
                if before == "comparison":
                    self.prepare_compare()
                name = "compare" if before == "comparison" else "propose"
                self.server.replies[name, "m0"] = (200, held)
                self.assertEqual(self.run_step(*options[before]).returncode, 1)
                first = self.state()["runs"][0]
                self.assertEqual(first["turns"][0]["outcome"], "held")
                self.server.replies.clear()
                self.server.calls.clear()
                self.server.kept.clear()
                if after == "comparison":
                    self.prepare_compare()
                later = self.run_step(*options[after], "--reviewed", "1:1")
                self.assertEqual(later.returncode, 1, later.stderr)
                self.assertTrue(all(n == "read" and "message_id" not in a for n, a in self.server.calls))
                original, current = self.state()["runs"]
                self.assertEqual(original, first)
                self.assertEqual(current["turns"], [dict(message_id="m0", conversation_id="c0", kind=after, outcome="blocked")])
                self.assertEqual(current["sessions"], 0)

    def test_exclusions_retain_individual_decisions_when_the_list_changes(self):
        for held_mid, refused_mid in [("m1", "m2"), ("m2", "m1")]:
            with self.subTest(held=held_mid):
                self.fresh_company()
                listed = self.company / "active"
                listed.write_text("m0@studio.example")
                self.server.replies = {("propose", held_mid): (200, held), ("propose", refused_mid): (403, lambda r: r)}
                write = ("write", "--all", "--customers", "active")
                self.assertEqual(self.run_step(*write).returncode, 1)
                first = self.state()["runs"][0]
                self.assertEqual({t["message_id"]: (t["kind"], t["outcome"]) for t in first["turns"]},
                                 {"m0": ("answer", "confirmed"), held_mid: ("exclusion", "held"), refused_mid: ("exclusion", "refused")})
                self.server.replies.clear()
                self.server.calls.clear()
                self.assertEqual(self.run_step(*write).returncode, 1)
                second = self.state()["runs"][1]
                self.assertEqual((second["unconfirmed_exclusions"], second["exclusions_attempted"]), (2, 0))
                listed.write_text("@studio.example")
                self.assertEqual(self.run_step(*write).returncode, 1)
                self.assertTrue(all(n == "read" and "message_id" not in a for n, a in self.server.calls))
                self.assertEqual(self.state()["runs"][0], first)
                for private in ("REAL-", "studio.example", "Mine", "Where is it?"):
                    self.assertNotIn(private, json.dumps(self.state()))

    def test_uncertain_save_cannot_be_retried_as_an_exclusion(self):
        self.server.replies["propose", "m1"] = (200, lambda r: None)
        self.assertEqual(self.run_step("write", "--sample", "1").returncode, 1)
        self.assertEqual(self.state()["runs"][0]["turns"][0]["outcome"], "uncertain")
        self.server.calls.clear()
        (self.company / "active").write_text("m0@studio.example")
        self.assertEqual(self.run_step("write", "--customers", "active").returncode, 1)
        self.assertEqual([a["message_id"] for n, a in self.server.calls if n == "propose"], ["m2"])

    def test_missing_save_access_leaves_the_selected_turn_safe_to_resume(self):
        self.assertEqual(self.run_step("write", "--sample", "1", DENY_DRAFT="1").returncode, 1)
        first = self.state()["runs"][0]
        self.assertEqual((first["turns"][0]["outcome"], first["saves_attempted"]), ("no_access", 0))
        self.assertFalse(self.server.kept)
        self.assertEqual(self.run_step("write").returncode, 0)
        self.assertEqual([a["message_id"] for n, a in self.server.calls if n == "propose"], ["m1"])

    def test_damaged_save_history_stops_before_calls(self):
        self.server.replies["propose", "m1"] = (200, held)
        self.assertEqual(self.run_step("write", "--sample", "1").returncode, 1)
        self.server.calls.clear()
        state = self.company / "work/replay/state.json"
        saved = self.state()
        for outcome in ("unknown", "not_attempted"):
            saved["runs"][0]["turns"][0]["outcome"] = outcome
            state.write_text(json.dumps(saved))
            self.assertEqual(self.run_step("write").returncode, 1)
            self.assertEqual(self.state(), saved)
            self.assertFalse(self.server.calls)

    def test_legacy_interruption_requires_review_without_inventing_receipts(self):
        state = self.company / "work/replay/state.json"
        state.parent.mkdir(parents=True)
        old = dict(step="write", selected=1, planned_exclusions=1, interrupted=True)
        state.write_text(json.dumps(dict(chosen=["m0"], runs=[old])))
        self.assertEqual(self.run_step("write").returncode, 1)
        self.assertEqual(self.run_step("write", "--reviewed", "1:1").returncode, 2)
        self.assertFalse(self.server.calls)
        later = self.run_step("write", "--reviewed", "1")
        self.assertEqual(later.returncode, 0, later.stderr)
        self.assertEqual(list(self.server.kept), ["m0"])
        self.assertEqual(self.state()["runs"][0], old)
        self.check_no_expansion(later)

    def test_legacy_usage_gap_alone_does_not_block_clean_work(self):
        state = self.company / "work/replay/state.json"
        state.parent.mkdir(parents=True)
        old = dict(step="write", selected=1, done=1, issues=0, sessions=1, usage_complete=False)
        state.write_text(json.dumps(dict(chosen=["m0"], runs=[old])))
        later = self.run_step("write")
        self.assertEqual(later.returncode, 0, later.stderr)
        self.assertEqual(list(self.server.kept), ["m0"])
        self.assertEqual(self.state()["runs"][0], old)
        self.check_no_expansion(later)

    def test_interruption_between_save_and_receipt_keeps_the_bounded_sample(self):
        checkpoints = []

        def at_save(reply):
            checkpoints.append(self.state())
            return reply

        self.server.persisted.add(("propose", "m1"))
        self.server.replies["propose", "m1"] = (200, at_save)
        first = self.run_step("write", "--sample", "1")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertRegex(first.stdout, r"\b3[.]0\b")
        self.assertIn("--sample", first.stdout)
        self.assertIn("--all", first.stdout)
        [checkpoint] = checkpoints
        self.assertEqual(checkpoint["chosen"], ["m1"])
        self.assertTrue(checkpoint["runs"][0]["interrupted"])
        self.assertNotIn("done", checkpoint["runs"][0])
        self.assertNotIn("interrupted", self.state()["runs"][0])

        # Restore exactly what was on disk when the service had saved but had not replied.
        (self.company / "work/replay/state.json").write_text(json.dumps(checkpoint))
        self.server.calls.clear()
        later = self.run_step("write")
        self.assertEqual(later.returncode, 0, later.stderr)
        self.assertEqual([name for name, _ in self.server.calls], ["read"])
        self.assertEqual(self.state()["chosen"], ["m1"])
        self.assertEqual(self.state()["runs"][0], checkpoint["runs"][0])
        self.assertIn("#1", later.stdout)
        self.check_no_expansion(later)

    def test_plain_writer_and_missing_usage_never_imply_free_sessions(self):
        for step, *args in (("write", "--sample", "1"), ("compare",)):
            run = self.run_step(step, *args, "--writer", "claude plain")
            self.assertEqual(run.returncode, 0, run.stderr)
            saved = self.state()["runs"][-1]
            self.assertEqual((saved["step"], saved["done"], saved["sessions"]), (step, 1, 1))
            self.assertIsNone(saved["usd_at_api_prices"])
            self.assertIsNone(saved["tokens_in"])
            self.assertIsNone(saved["tokens_out"])
            self.assertFalse(saved["usage_complete"])
            self.assertNotIn("USD", run.stdout)
            self.check_no_expansion(run)
        self.assertEqual(self.server.kept["m1"]["compare"]["verdict"], "wrong")
        later = self.run_step("write", "--sample", "1")
        self.assertEqual(later.returncode, 0, later.stderr)
        self.assertTrue(self.state()["runs"][-1]["usage_complete"])
        self.check_no_expansion(later)

    def test_partial_usage_preserves_receipts_and_only_reported_amounts(self):
        bad = {"usage": {"input_tokens": True, "output_tokens": "REAL-private"}, "total_cost_usd": -1}
        run = self.run_step("write", "--sample", "2", METRICS=json.dumps(bad), METRICS_ON="Thanks")
        self.assertEqual(run.returncode, 0, run.stderr)
        saved = self.state()["runs"][0]
        self.assertEqual((saved["sessions"], saved["done"], saved["issues"]), (2, 2, 0))
        self.assertEqual((saved["token_sessions"], saved["cost_sessions"]), (1, 1))
        self.assertEqual((saved["tokens_in"], saved["tokens_out"], saved["usd_at_api_prices"]), (10, 5, 0.01))
        self.assertFalse(saved["usage_complete"])
        self.assertNotIn("REAL-", run.stdout + run.stderr + json.dumps(self.state()))
        self.check_no_expansion(run)
        self.assertEqual(set(self.server.kept), {"m0", "m2"})
        self.server.calls.clear()
        later = self.run_step("write")
        self.assertEqual(later.returncode, 0, later.stderr)
        self.assertEqual([name for name, _ in self.server.calls], ["read"])
        self.assertEqual(self.state()["runs"][0], saved)
        self.check_no_expansion(later)

    def check_interrupted_write(self, workers):
        listed = self.company / "active.txt"
        listed.write_text("m0@studio.example m1@studio.example")
        self.server.replies["propose", "m2"] = (200, held)
        write = ("write", "--customers", "active.txt")
        run = self.run_step(*write, "--parallel", workers, TOOLS='["Bash"]', TOOLS_ON="Refund me")
        self.assertEqual(run.returncode, 1)
        self.assertTrue(run.stderr)
        self.assertNotIn("Traceback", run.stderr)
        self.assertRegex(run.stdout, r"\b30\b")
        self.assertEqual([args["message_id"] for name, args in self.server.calls if name == "propose"], ["m2", "m0"])
        self.assertEqual(self.state()["chosen"], ["m0", "m1"])
        saved = self.state()["runs"][-1]
        self.assertEqual((saved["done"], saved["sessions"], saved["unconfirmed"]), (1, 2, 1))
        self.assertEqual((saved["exclusions_held"], saved["unconfirmed_exclusions"], saved["tools_enabled"]), (1, 1, 1))
        self.assertEqual((saved["issues"], saved["tokens_in"], saved["tokens_out"]), (2, 20, 10))
        self.assertEqual((saved["saves_attempted"], saved["exclusions_attempted"]), (1, 1))
        for private in ("REAL-", "Refund me", "studio.example", "Mine", "Bash"):
            self.assertNotIn(private, run.stdout + run.stderr + json.dumps(self.state()))

        # The held exclusion leaves the window. A fresh process cannot infer its outcome.
        del self.server.questions["m2"]
        self.server.questions["m3"] = QUESTIONS["m0"] | {"message_id": "m3"}
        listed.write_text("@studio.example")
        self.server.calls.clear()
        later = self.run_step(*write)
        self.assertEqual(later.returncode, 0, later.stderr)
        first, current = self.state()["runs"]
        self.assertEqual(first, saved)
        self.assertEqual((current["eligible"], current["selected"], current["done"]), (2, 1, 1))
        self.assertEqual([a["message_id"] for n, a in self.server.calls if n == "propose"], ["m1"])
        self.assertIn("#1", later.stdout)
        for result in (run, later):
            self.assertIn("HappyToHelp", result.stdout)
            self.check_no_expansion(result)

    def test_tools_after_a_save_and_held_exclusion(self):
        self.check_interrupted_write("1")

    def test_tools_alongside_a_save_and_held_exclusion(self):
        self.check_interrupted_write("2")

    def test_tools_stop_queued_work_without_losing_the_selection(self):
        run = self.run_step("write", "--parallel", "1", TOOLS='["Bash"]', TOOLS_ON="Refund me", AFTER="null")
        self.assertEqual(run.returncode, 1)
        self.assertEqual(self.state()["chosen"], list(QUESTIONS))
        saved = self.state()["runs"][0]
        self.assertEqual((saved["tools_enabled"], saved["unstarted_turns"], saved["unconfirmed"]), (1, 1, 2))
        self.assertEqual((saved["sessions"], saved["done"], saved["usd_at_api_prices"]), (2, 1, 0.02))
        self.assertEqual([a["message_id"] for n, a in self.server.calls if n == "read" and "message_id" in a], ["m0", "m1"])
        self.assertEqual(list(self.server.kept), ["m0"])
        self.server.calls.clear()
        self.server.questions["m3"] = QUESTIONS["m1"] | {"message_id": "m3"}
        later = self.run_step("write")
        self.assertEqual(later.returncode, 0, later.stderr)
        self.assertCountEqual([a["message_id"] for n, a in self.server.calls if n == "propose"], ["m1", "m2"])
        self.assertEqual(self.state()["runs"][0], saved)
        self.assertEqual(self.state()["chosen"], list(QUESTIONS))
        self.check_no_expansion(later)

    def test_tools_in_one_comparison_batch_preserve_the_other_batch(self):
        for n in range(3, 10):
            self.server.questions[f"m{n}"] = QUESTIONS["m0"] | {"message_id": f"m{n}"}
        self.prepare_compare()
        noise = 'null\n{"type":"rate_limit_event","rate_limit_info":{"unifiedWindows":[null]}}'
        run = self.run_step("compare", TOOLS='["Bash"]', TOOLS_ON="Refund me", BEFORE=noise, AFTER="null")
        self.assertEqual(run.returncode, 1)
        self.assertTrue(run.stderr)
        self.assertNotIn("REAL-", run.stdout + run.stderr + json.dumps(self.state()))
        self.check_no_expansion(run)
        self.assertEqual([args["message_id"] for name, args in self.server.calls if name == "compare"], ["m9"])
        saved = self.state()["runs"][0]
        self.assertEqual((saved["done"], saved["saves_attempted"], saved["issues"]), (1, 1, 1))
        self.assertEqual((saved["sessions"], saved["tools_enabled"], saved["unconfirmed"]), (2, 1, 8))
        self.assertEqual((saved["tokens_in"], saved["tokens_out"]), (20, 10))
        self.assertRegex(run.stdout, r"\b30\b")
        self.assertEqual(self.server.kept["m9"]["compare"]["verdict"], "wrong")

    def test_mcp_with_malformed_usage_stops_before_the_next_batch(self):
        for n in range(3, 10):
            self.server.questions[f"m{n}"] = QUESTIONS["m0"] | {"message_id": f"m{n}"}
        self.prepare_compare()
        run = self.run_step("compare", "--parallel", "1", MCP='["REAL-mcp"]',
                            METRICS='{"usage":["REAL-bad"],"total_cost_usd":NaN}', AFTER="null")
        self.assertEqual(run.returncode, 1)
        self.assertFalse(any(name == "compare" or args.get("message_id") == "m9" for name, args in self.server.calls))
        saved = self.state()["runs"][0]
        self.assertEqual((saved["sessions"], saved["tools_enabled"], saved["unstarted_turns"]), (1, 1, 1))
        self.assertEqual(saved["saves_attempted"], 0)
        self.assertEqual((saved["selected"], saved["done"], saved["unconfirmed"]), (9, 0, 9))
        self.assertIsNone(saved["usd_at_api_prices"])
        self.assertNotIn("REAL-", run.stdout + run.stderr + json.dumps(self.state()))
        self.server.calls.clear()
        later = self.run_step("compare", "--parallel", "1")
        self.assertEqual(later.returncode, 0, later.stderr)
        self.assertEqual(self.state()["runs"][0], saved)
        self.assertEqual(self.state()["runs"][1]["done"], 9)
        self.assertCountEqual([a["message_id"] for n, a in self.server.calls if n == "compare"],
                              [mid for mid in self.server.questions if mid != "m2"])
        self.assertIn("#1", later.stdout)

    def test_only_the_listed_customers_are_answered_and_a_corrected_list_takes_one_back_in(self):
        would = lambda: {key: value["propose"]["would"] for key, value in self.server.kept.items()}
        listed = self.company / "customers.csv"
        listed.write_text("email,status\nm0@studio.example,active\nm1@studio.example,canceled\n")
        self.assertEqual((self.run_step("write", "--all", "--customers", str(listed)).returncode, would()), (2, {}), "a customer who left would count")
        listed.write_text("id,email\n1,M0@studio.example\n")
        done = self.run_step("write", "--all", "--customers", str(listed))
        self.assertEqual((done.returncode, would()), (0, {"m0": "reply", "m1": "left_out", "m2": "left_out"}), done.stderr)
        self.assertIn("2 messages are left out", done.stdout)
        listed.write_text("m0@studio.example, m2@studio.example")
        self.assertEqual(self.run_step("write", "--all", "--customers", str(listed)).returncode, 0)
        self.assertEqual(would(), {"m0": "reply", "m1": "left_out", "m2": "reply"})
        listed.write_text("m2@studio.example")
        self.assertEqual(self.run_step("write", "--all", "--customers", str(listed)).returncode, 0)
        self.assertEqual(would(), {"m0": "left_out", "m1": "left_out", "m2": "reply"}, "also one that was written before")


if __name__ == "__main__":
    unittest.main()
