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
print(json.dumps({"type": "system", "subtype": "init", "tools": json.loads(os.environ.get("TOOLS", "[]")), "mcp_servers": []}))
print(json.dumps({"type": "result", "result": json.dumps(answer), "usage": {"input_tokens": 10, "output_tokens": 5}, "total_cost_usd": 0.01}))
"""


class Door(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        call = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["params"]
        name, args, kept = call["name"].rsplit(".", 1)[1], call["arguments"], self.server.kept
        out = {key for key, value in kept.items() if value.get("propose", {}).get("would") == "left_out"}
        rows = [row for key, row in QUESTIONS.items() if (key in out if args.get("view") == "left_out" else key not in out and (args.get("view") in ("to_compare", "looked")) == (key in kept))]
        if name != "read":
            kept.setdefault(args["message_id"], {})[name] = args
            result = {"recorded": {}}
        elif "message_id" in args:
            row = QUESTIONS[args["message_id"]]
            result = {"turn": {"subject": row["subject"], "created_at": row["created_at"], "known": {"earlier_answers": [], "articles": []},
                               "messages": [{"from": "customer", "content": row["words"], "created_at": row["created_at"], "attachments": 0}]}}
        elif args["view"] in ("not_looked", "left_out", "looked"):
            result = {"turns": [{key: row[key] for key in ("message_id", "conversation_id", "created_at")} | {"requester": {"email": row["message_id"] + "@Studio.example"}} for row in rows]}
        else:
            result = {"turns": [{"message_id": row["message_id"], "conversation_id": row["conversation_id"], "customer": row["words"], "manager": kept[row["message_id"]]["propose"] | {"action": ""},
                                 "actual": {"reply": {"text": row["real"]}}} for row in rows if row["real"] and "compare" not in kept[row["message_id"]]]}
        if "turns" in result:
            result |= {"totals": {"turns": 3, "looked_at": len(kept) or 1}, "next_page": None, "page_url": "http://desk.example/page"}
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"structuredContent": result}}).encode()
        self.send_response(200)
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
        self.server.kept = {}
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        access = json.dumps({"access_token": "t", "resource": f"http://127.0.0.1:{self.server.server_port}/mcp"})
        for name, text in (("rer", f"#!/bin/sh\necho '{access}'\n"), ("claude", SESSION % sys.executable)):
            (tools / name).write_text(text)
            (tools / name).chmod(0o755)
        self.env = {"PATH": f"{tools}:{os.environ.get('PATH', '/usr/bin:/bin')}", "HOME": folder.name, "SEEN": str(self.company / "seen")}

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
        self.assertNotIn("REAL-", done.stdout + (self.company / "work/replay/state.json").read_text())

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
