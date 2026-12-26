"""A replay in one sitting against a small HappyToHelp door on this computer, with a stand-in for the model session."""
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
items = json.loads(given).get("items")
answer = {"verdicts": [{"n": item["n"], "verdict": "wrong", "why": "It says something else."} for item in items]} if items else {"would": "reply", "reply": "Mine", "action": "", "needs": ""}
if items and os.environ.get("MISSING"):
    answer["verdicts"].pop()
print(json.dumps({"type": "system", "subtype": "init", "tools": json.loads(os.environ.get("TOOLS", "[]")), "mcp_servers": []}))
print(json.dumps({"type": "result", "result": json.dumps(answer), "usage": {"input_tokens": 10, "output_tokens": 5}, "total_cost_usd": 0.01}))
"""


class Door(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        call = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["params"]
        name, args, kept = call["name"].rsplit(".", 1)[1], call["arguments"], self.server.kept
        out = {key for key, value in kept.items() if value.get("propose", {}).get("would") == "left_out"}
        rows = [row for key, row in self.server.questions.items() if (key in out if args.get("view") == "left_out" else key not in out and (args.get("view") in ("to_compare", "looked")) == (key in kept))]
        self.server.calls.append((name, args))
        if name == "compare" and args["message_id"] in self.server.replies:
            status, reply = self.server.replies[args["message_id"]]
            return self.respond(status, reply)
        if name != "read":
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
        self.respond(200, {"structuredContent": result})

    def respond(self, status, result):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": result}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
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
        self.server.questions = QUESTIONS.copy()
        self.server.kept = {}
        self.server.calls, self.server.pages, self.server.replies = [], [], {}
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        access = json.dumps({"access_token": "t", "resource": f"http://127.0.0.1:{self.server.server_port}/mcp"})
        for name, text in (("rer", f"#!/bin/sh\necho '{access}'\n"), ("claude", SESSION % sys.executable)):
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

    def prepare_compare(self):
        self.server.kept = {mid: {"propose": {"would": "reply", "reply": "Mine"}} for mid in self.server.questions}

    def check_incomplete(self, confirmed, calls, reason, **env):
        self.server.calls.clear()
        run = self.run_step("compare", **env)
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
        self.server.replies["m1"] = (200, {"isError": True, "content": [{"text": "REAL-refusal"}]})
        run = self.check_incomplete(1, ["m0", "m1"], "refused")
        self.assertIn("15 tokens", run.stdout)
        self.assertIn("compare", self.server.kept["m0"])
        self.assertNotIn("compare", self.server.kept["m1"])

    def test_uncertain_is_neither_a_receipt_nor_a_refusal(self):
        self.prepare_compare()
        for status, result in [(200, {}), (200, {"structuredContent": {}}), (503, {"isError": True})] + [
            (200, {"structuredContent": {"recorded": receipt}}) for receipt in
            [None, {}, [], {"id": "c0"}, {"message_id": "m0"}, {"id": "c0 ", "message_id": "m0"},
             {"id": "c0", "message_id": "M0"}, {"id": 0, "message_id": "m0"}, {"id": "c0", "message_id": 0}]]:
            with self.subTest(status=status, result=result):
                self.server.replies["m0"] = (status, result)
                run = self.check_incomplete(0, ["m0"], "uncertain")
                self.assertNotIn("refused", run.stderr.lower())
                self.assertIn("15 tokens", run.stdout)

    def test_partial_batch_and_parallel_successes_on_the_same_conversation(self):
        for n in range(3, 11):
            self.server.questions[f"m{n}"] = QUESTIONS["m0"] | {"message_id": f"m{n}"}
        self.prepare_compare()
        self.server.replies["m1"] = (200, {"structuredContent": {"recorded": {"id": "c0", "message_id": "m0"}}})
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

    def test_changing_totals_without_duplicates_still_warn(self):
        self.prepare_compare()
        self.server.pages = [{"next_page": 2}, {"turns": [], "totals": {"turns": 4, "looked_at": 3}}]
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
