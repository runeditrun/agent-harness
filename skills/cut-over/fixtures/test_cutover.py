"""The cutover flow against a fake Cloudflare, a fake edge (curl) and a fake Business (rer): the network edge only."""

from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from urllib.parse import parse_qs, urlsplit

SCRIPT = Path(__file__).resolve().parents[1] / "cutover.py"
HOST = "status.example.test"
TOKENS = {"tok-owner": "tid-owner", "tok-other": "tid-other"}


class World:
    """A zone with a DNS-only CNAME and two CAA at HOST, a proxied apex, and what its edge would answer."""

    def __init__(self):
        self.records = {
            "r-cname": {"id": "r-cname", "type": "CNAME", "name": HOST, "content": "old.vendor.example", "proxied": False, "ttl": 300},
            "r-caa1": {"id": "r-caa1", "type": "CAA", "name": HOST, "content": '0 issue "letsencrypt.org"', "proxied": False,
                       "ttl": 1, "data": {"flags": 0, "tag": "issue", "value": "letsencrypt.org"}},
            "r-caa2": {"id": "r-caa2", "type": "CAA", "name": HOST, "content": '0 issue "amazon.com"', "proxied": False,
                       "ttl": 1, "data": {"flags": 0, "tag": "issue", "value": "amazon.com"}},
            "r-apex": {"id": "r-apex", "type": "A", "name": "localhost", "content": "192.0.2.1", "proxied": True, "ttl": 1},
        }
        self.routes = {}
        self.route_patterns = {}
        self.writes = []
        self.serial = 0
        self.fail_after_flip = False
        self.hold_edge = threading.Event()
        self.hold_edge.set()

    def edge(self, host):
        self.hold_edge.wait()
        route = any(r["pattern"] == host + "/*" for r in self.routes.values())
        proxied = any(r["name"] == host and r["proxied"] for r in self.records.values())
        if route and proxied and self.fail_after_flip:
            return 502, "bad gateway"
        return (200, "successor ok") if route else (421, "misdirected")

    def handle(self, method, url, token, body):
        path, query = url.path, {k: v[0] for k, v in parse_qs(url.query).items()}
        if path == "/__edge":
            code, text = self.edge(query["host"])
            return 200, {"code": code, "body": text}
        if token not in TOKENS:
            return 403, {"success": False, "errors": [{"code": 10000}]}
        ok = lambda result, **extra: (200, {"success": True, "result": result, **extra})
        if path == "/zones":
            return ok([{"id": "z1", "name": "example.test", "account": {"id": "a1"}}] if query.get("name") == "example.test" else [])
        if path == "/user/tokens/verify":
            return ok({"id": TOKENS[token], "status": "active"})
        if path == "/accounts/a1/workers/domains":
            return ok([])
        if path == "/zones/z1/dns_records" and method == "GET":
            rows = [r for r in self.records.values() if ("name" not in query or r["name"] == query["name"])
                    and ("proxied" not in query or r["proxied"])]
            return ok([dict(r) for r in rows], result_info={"page": 1, "total_pages": 1})
        if path == "/zones/z1/workers/routes" and method == "GET":
            return ok(list(self.routes.values()))
        self.writes.append((method, path, body))
        self.serial += 1
        if path == "/zones/z1/dns_records" and method == "POST":
            rid = f"r-new{self.serial}"
            self.records[rid] = {"id": rid, "proxied": False, **body,
                                 "content": body.get("content") or f'{body["data"]["flags"]} {body["data"]["tag"]} "{body["data"]["value"]}"'}
            return ok({"id": rid})
        if path.startswith("/zones/z1/dns_records/"):
            rid = path.rsplit("/", 1)[1]
            if method == "DELETE":
                self.records.pop(rid)
                return ok({"id": rid})
            self.records[rid].update(body)
            if body.get("proxied"):
                self.records[rid]["ttl"] = 1
            return ok(dict(self.records[rid]))
        if path == "/zones/z1/workers/routes" and method == "POST":
            rid = f"route{self.serial}"
            self.routes[rid] = {"id": rid, **body}
            self.route_patterns[rid] = body["pattern"]
            return ok({"id": rid})
        if path.startswith("/zones/z1/workers/routes/") and method == "DELETE":
            self.routes.pop(path.rsplit("/", 1)[1])
            return ok({})
        return 404, {"success": False, "errors": [{"code": 7003}]}

    def live_writes(self):
        live = {"r-cname", "r-caa1", "r-caa2"} | {rid for rid, p in self.route_patterns.items() if p.startswith(HOST + "/")}
        return [w for w in self.writes if HOST in json.dumps(w[2]) or w[1].rsplit("/", 1)[1] in live]


FAKE_CURL = """#!/usr/bin/env python3
import json, os, sys, urllib.request
args = sys.argv[1:]
out = args[args.index("-o") + 1]
host = args[-1].split("/")[2]
answer = json.load(urllib.request.urlopen(os.environ["CLOUDFLARE_API_BASE"] + "/__edge?host=" + host))
open(out, "w").write(answer["body"])
print(answer["code"], end="")
"""
FAKE_RER = """#!/usr/bin/env python3
import os, sys
assert sys.argv[1:] == ["read_handover", "--json"]
print(open(os.path.join(os.environ["FAKE_BUSINESS"], "handover.json")).read())
"""


class Cutover(unittest.TestCase):
    def setUp(self):
        self.world = World()
        world = self.world

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def answer(self):
                size = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(size)) if size else None
                token = (self.headers.get("Authorization") or "").removeprefix("Bearer ")
                code, payload = world.handle(self.command, urlsplit(self.path), token, body)
                data = json.dumps(payload).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_PATCH = do_DELETE = answer

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.folder = Path(tempfile.mkdtemp())
        bin_dir = self.folder / "bin"
        bin_dir.mkdir()
        for name, text in (("curl", FAKE_CURL), ("rer-fake", FAKE_RER)):
            (bin_dir / name).write_text(text)
            (bin_dir / name).chmod(0o755)
        self.env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "CLOUDFLARE_API_TOKEN": "tok-owner",
                    "CLOUDFLARE_API_BASE": f"http://127.0.0.1:{self.server.server_port}",
                    "RER_BUSINESS_CALL": str(bin_dir / "rer-fake"), "FAKE_BUSINESS": str(self.folder)}
        self.plan = self.folder / "record/cutovers" / HOST / "plan.json"
        self.answer(None)

    def tearDown(self):
        self.world.hold_edge.set()
        self.server.shutdown()
        self.server.server_close()

    def run_cutover(self, *args, token=None):
        env = {**self.env, **({"CLOUDFLARE_API_TOKEN": token} if token else {})}
        return subprocess.run([sys.executable, str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=60)

    def answer(self, value, request=None, at=None, domain="example.test"):
        answers = [] if value is None else [{"id": 7, "session": "s", "class": "cutover", "answer": value,
                                             "request_id": request or self.request_id(),
                                             "at": at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}]
        (self.folder / "handover.json").write_text(json.dumps({"primary_domain": domain, "stopped": False,
                                                               "decision_answers": answers}))

    def request_id(self):
        return "cutover-" + json.loads(self.plan.read_text())["digest"][:16]

    def prepared(self):
        made = self.run_cutover("plan", "--hostname", HOST, "--zone", "example.test", "--worker", "status-new",
                                "--path", "/health", "--expect", "successor", "--primary-domain", "example.test",
                                "--out", str(self.plan), "--drain-seconds", "1", "--check-tries", "2", "--check-pause", "0")
        self.assertEqual(made.returncode, 0, made.stderr)
        rehearsed = self.run_cutover("rehearse", "--plan", str(self.plan), "--label", "rehearsal-1")
        self.assertEqual(rehearsed.returncode, 0, rehearsed.stderr)
        self.asked = self.run_cutover("ask", "--plan", str(self.plan))
        self.assertEqual(self.asked.returncode, 0, self.asked.stderr)

    def live(self):
        return sorted((r["id"], r["proxied"], r["ttl"]) for r in self.world.records.values() if r["name"] == HOST), \
            sorted(r["pattern"] for r in self.world.routes.values())

    def test_preparation_writes_nothing_live_and_only_the_owners_exact_yes_moves(self):
        before = self.live()
        self.prepared()
        plan = json.loads(self.plan.read_text())
        self.assertEqual(plan["rehearsal"]["result"], "passed")
        self.assertFalse([r for r in self.world.records.values() if r["name"].startswith("rehearsal-1.")], "copy removed")
        need = json.loads(Path(json.loads(self.asked.stdout)["need_file"]).read_text())
        self.assertEqual((need["class"], need["request_id"]), ("cutover", self.request_id()))
        for value, domain in (("always", "example.test"), ("covered", "example.test"), ("no", "example.test"),
                              ("yes", "other.test")):
            self.answer(value, domain=domain)
            self.assertEqual(self.run_cutover("apply", "--plan", str(self.plan)).returncode, 3, value)
        self.answer("yes", request="cutover-0000000000000000")
        self.assertEqual(self.run_cutover("apply", "--plan", str(self.plan)).returncode, 3)
        self.assertEqual(self.live(), before)
        self.assertEqual(self.world.live_writes(), [], "preparation and refusals write nothing at the live name")

    def test_yes_applies_once_restore_puts_back_exactly_and_nothing_replays(self):
        before = self.live()
        self.prepared()
        self.answer("yes")
        applied = self.run_cutover("apply", "--plan", str(self.plan))
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertEqual(self.world.edge(HOST)[0], 200)
        self.assertEqual(self.run_cutover("apply", "--plan", str(self.plan)).returncode, 3)
        restored = self.run_cutover("restore", "--plan", str(self.plan))
        self.assertEqual(restored.returncode, 0, restored.stderr)
        self.assertEqual(self.live(), before)
        self.assertEqual(self.world.edge(HOST)[0], 421)
        writes = len(self.world.writes)
        self.assertEqual(self.run_cutover("apply", "--plan", str(self.plan)).returncode, 3)
        self.assertEqual(self.run_cutover("restore", "--plan", str(self.plan)).returncode, 0)
        self.assertEqual(len(self.world.writes), writes, "a used plan neither reapplies nor restores twice")

    def test_changed_name_other_credential_or_old_yes_refuse_before_any_write(self):
        self.prepared()
        self.answer("yes")
        self.world.records["r-cname"]["content"] = "elsewhere.vendor.example"
        self.assertEqual(self.run_cutover("apply", "--plan", str(self.plan)).returncode, 3)
        self.world.records["r-cname"]["content"] = "old.vendor.example"
        self.assertEqual(self.run_cutover("apply", "--plan", str(self.plan), token="tok-other").returncode, 3)
        old = (datetime.now(timezone.utc) - timedelta(hours=25)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.answer("yes", at=old)
        self.assertEqual(self.run_cutover("apply", "--plan", str(self.plan)).returncode, 3)
        self.assertEqual(self.world.live_writes(), [])

    def test_interrupted_apply_resumes_without_repeating_and_a_failed_check_puts_the_name_back(self):
        before = self.live()
        self.prepared()
        self.answer("yes")
        self.world.hold_edge.clear()
        running = subprocess.Popen([sys.executable, str(SCRIPT), "apply", "--plan", str(self.plan)], env=self.env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 20
        while not self.world.routes and time.time() < deadline:
            time.sleep(0.05)
        time.sleep(0.3)
        running.send_signal(signal.SIGKILL)
        running.wait()
        self.world.hold_edge.set()
        self.world.fail_after_flip = True
        failed = self.run_cutover("apply", "--plan", str(self.plan))
        self.assertEqual(failed.returncode, 3)
        posts = [w for w in self.world.writes if w[:2] == ("POST", "/zones/z1/workers/routes") and HOST in json.dumps(w)]
        self.assertEqual(len(posts), 1, "the resumed run found its route and did not create another")
        order = [(m, p.rsplit("/", 1)[1]) for m, p, _ in self.world.live_writes()]
        patches = [i for i, w in enumerate(order) if w == ("PATCH", "r-cname")]
        deleted = [i for i, w in enumerate(order) if w[0] == "DELETE"]
        self.assertEqual((len(patches), len(deleted)), (2, 1))
        self.assertLess(patches[1], deleted[0], "un-proxy and drain before the route goes")
        self.assertEqual(self.live(), before)


if __name__ == "__main__":
    unittest.main()
