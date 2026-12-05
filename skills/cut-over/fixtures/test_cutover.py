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
HOST = "status.example.net"
ACCOUNT_ID = "a253b08dca924669a256224043bc1821"
ZONE_ID = "748bcbfbaf324c6bb88bc4601628ef3a"
CNAME_ID = "316a6617ab634a67b06b1ded04247a1f"
CAA_LETSENCRYPT_ID = "0b5d508b165d47b4b60ea235c8b39238"
CAA_AMAZON_ID = "dccbd96968f04a169db915b2e76a411d"
APEX_ID = "41e32d04dd3f47ac8d0b008aac4d658b"
RECORDS_PATH = f"/zones/{ZONE_ID}/dns_records"
ROUTES_PATH = f"/zones/{ZONE_ID}/workers/routes"
TOKENS = {"tok-owner": "9e5d339e987a4d99a92e61572dec4540", "tok-other": "8ace7ddfb509484f9450615b46144863"}
OWNER = {"id": "8a1aa1d9-88c7-4601-86cb-8a41c060b3ba", "name": "Example Owner"}


class World:
    """A zone with a DNS-only CNAME and two CAA at HOST, a proxied apex, and what its edge would answer."""

    def __init__(self):
        self.records = {
            CNAME_ID: {"id": CNAME_ID, "type": "CNAME", "name": HOST, "content": "old.vendor.example",
                       "proxied": False, "ttl": 300},
            CAA_LETSENCRYPT_ID: {"id": CAA_LETSENCRYPT_ID, "type": "CAA", "name": HOST,
                                 "content": '0 issue "letsencrypt.org"', "proxied": False, "ttl": 1,
                                 "data": {"flags": 0, "tag": "issue", "value": "letsencrypt.org"}},
            CAA_AMAZON_ID: {"id": CAA_AMAZON_ID, "type": "CAA", "name": HOST, "content": '0 issue "amazon.com"',
                            "proxied": False, "ttl": 1, "data": {"flags": 0, "tag": "issue", "value": "amazon.com"}},
            APEX_ID: {"id": APEX_ID, "type": "A", "name": "localhost", "content": "192.0.2.1",
                      "proxied": True, "ttl": 1},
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
            return ok([{"id": ZONE_ID, "name": "example.net", "account": {"id": ACCOUNT_ID}}] if query.get("name") == "example.net" else [])
        if path == "/user/tokens/verify":
            return ok({"id": TOKENS[token], "status": "active"})
        if path == f"/accounts/{ACCOUNT_ID}/workers/domains":
            return ok([])
        if path == RECORDS_PATH and method == "GET":
            rows = [r for r in self.records.values() if ("name" not in query or r["name"] == query["name"])
                    and ("proxied" not in query or r["proxied"])]
            return ok([dict(r) for r in rows], result_info={"page": 1, "total_pages": 1})
        if path == ROUTES_PATH and method == "GET":
            return ok(list(self.routes.values()))
        self.writes.append((method, path, body))
        self.serial += 1
        if path == RECORDS_PATH and method == "POST":
            rid = f"{self.serial:032x}"
            self.records[rid] = {"id": rid, "proxied": False, **body,
                                 "content": body.get("content") or f'{body["data"]["flags"]} {body["data"]["tag"]} "{body["data"]["value"]}"'}
            return ok({"id": rid})
        if path.startswith(RECORDS_PATH + "/"):
            rid = path.rsplit("/", 1)[1]
            if method == "DELETE":
                self.records.pop(rid)
                return ok({"id": rid})
            self.records[rid].update(body)
            if body.get("proxied"):
                self.records[rid]["ttl"] = 1
            return ok(dict(self.records[rid]))
        if path == ROUTES_PATH and method == "POST":
            rid = f"{self.serial:032x}"
            self.routes[rid] = {"id": rid, **body}
            self.route_patterns[rid] = body["pattern"]
            return ok({"id": rid})
        if path.startswith(ROUTES_PATH + "/") and method == "DELETE":
            self.routes.pop(path.rsplit("/", 1)[1])
            return ok({})
        return 404, {"success": False, "errors": [{"code": 7003}]}

    def live_writes(self):
        live = {CNAME_ID, CAA_LETSENCRYPT_ID, CAA_AMAZON_ID} | {rid for rid, p in self.route_patterns.items() if p.startswith(HOST + "/")}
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
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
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

    def answer(self, value, *, request=None, at=None, domain="example.net", stopped=False, **fields):
        answers = []
        if value is not None:
            answers.append({"id": 7, "session": "s", "class": "cutover", "answer": value,
                            "request_id": request or self.request_id(), "plan_digest": self.plan_digest(),
                            "answered_by": OWNER,
                            "at": at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), **fields})
        (self.folder / "handover.json").write_text(json.dumps({"primary_domain": domain, "stopped": stopped,
                                                               "decision_answers": answers}))

    def plan_digest(self):
        return json.loads(self.plan.read_text())["digest"]

    def request_id(self):
        return "cutover-" + self.plan_digest()[:16]

    def make_plan(self):
        made = self.run_cutover("plan", "--hostname", HOST, "--zone", "example.net", "--worker", "status-new",
                                "--path", "/health", "--expect", "successor", "--primary-domain", "example.net",
                                "--out", str(self.plan), "--drain-seconds", "1", "--check-tries", "2", "--check-pause", "0")
        self.assertEqual(made.returncode, 0, made.stderr)

    def rehearse_and_ask(self):
        rehearsed = self.run_cutover("rehearse", "--plan", str(self.plan), "--label", "rehearsal-1")
        self.assertEqual(rehearsed.returncode, 0, rehearsed.stderr)
        self.asked = self.run_cutover("ask", "--plan", str(self.plan))
        self.assertEqual(self.asked.returncode, 0, self.asked.stderr)

    def prepared(self):
        self.make_plan()
        self.rehearse_and_ask()

    def assert_refused_without_writes(self, command, *args, token=None):
        writes = list(self.world.writes)
        result = self.run_cutover(command, "--plan", str(self.plan), *args, token=token)
        self.assertEqual(result.returncode, 3, result.stderr or result.stdout)
        self.assertEqual(self.world.writes, writes, command)

    def live(self):
        return sorted((r["id"], r["proxied"], r["ttl"]) for r in self.world.records.values() if r["name"] == HOST), \
            sorted(r["pattern"] for r in self.world.routes.values())

    def test_preparation_writes_nothing_live_and_only_the_owners_exact_yes_moves(self):
        before = self.live()
        self.make_plan()
        unrehearsed = self.plan.read_text()
        self.assert_refused_without_writes("rehearse", "--label", "rehearsal-1", token="tok-other")
        self.assertEqual(self.plan.read_text(), unrehearsed)
        self.rehearse_and_ask()
        plan = json.loads(self.plan.read_text())
        self.assertEqual(plan["rehearsal"]["result"], "passed")
        self.assertFalse([r for r in self.world.records.values() if r["name"].startswith("rehearsal-1.")], "copy removed")
        need_text = Path(json.loads(self.asked.stdout)["need_file"]).read_text()
        need = json.loads(need_text)
        self.assertEqual((need["class"], need["request_id"]), ("cutover", self.request_id()))
        self.assertEqual(need["plan"], plan)
        for identity in (*TOKENS, *TOKENS.values()):
            self.assertNotIn(identity, need_text)
        for value, domain in (("always", "example.net"), ("covered", "example.net"), ("no", "example.net"),
                              ("yes", "other.test")):
            with self.subTest(answer=value, domain=domain):
                self.answer(value, domain=domain)
                self.assert_refused_without_writes("apply")
        digest = self.plan_digest()
        wrong_digest = digest[:-1] + ("0" if digest[-1] != "0" else "1")
        for fields in ({"request": self.request_id() + "-different"}, {"plan_digest": wrong_digest},
                       {"plan_digest": None}, {"answered_by": {"id": "", "name": OWNER["name"]}}, {"stopped": True}):
            with self.subTest(**fields):
                self.answer("yes", **fields)
                self.assert_refused_without_writes("apply")
        self.assertEqual(self.live(), before)
        self.assertEqual(self.world.live_writes(), [], "preparation and refusals write nothing at the live name")

    def test_yes_applies_once_restore_puts_back_exactly_and_nothing_replays(self):
        before = self.live()
        self.prepared()
        self.answer("yes")
        applied = self.run_cutover("apply", "--plan", str(self.plan))
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertEqual(self.world.edge(HOST)[0], 200)
        self.assert_refused_without_writes("apply")
        self.assert_refused_without_writes("restore", token="tok-other")
        self.answer(None, stopped=True)
        restored = self.run_cutover("restore", "--plan", str(self.plan))
        self.assertEqual(restored.returncode, 0, restored.stderr)
        self.assertEqual(self.live(), before)
        self.assertEqual(self.world.edge(HOST)[0], 421)
        writes = len(self.world.writes)
        self.answer("yes")
        self.assert_refused_without_writes("apply")
        self.assertEqual(self.run_cutover("restore", "--plan", str(self.plan)).returncode, 0)
        self.assertEqual(len(self.world.writes), writes, "a used plan neither reapplies nor restores twice")

    def test_changed_name_other_credential_or_old_yes_refuse_before_any_write(self):
        self.prepared()
        self.answer("yes")
        self.world.records[CNAME_ID]["content"] = "elsewhere.vendor.example"
        self.assert_refused_without_writes("apply")
        self.world.records[CNAME_ID]["content"] = "old.vendor.example"
        self.assert_refused_without_writes("apply", token="tok-other")
        old = (datetime.now(timezone.utc) - timedelta(hours=25)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.answer("yes", at=old)
        self.assert_refused_without_writes("apply")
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
        self.assertTrue(self.world.routes, "the interruption left the live route to resume")
        self.assert_refused_without_writes("apply", token="tok-other")
        self.world.fail_after_flip = True
        failed = self.run_cutover("apply", "--plan", str(self.plan))
        self.assertEqual(failed.returncode, 3)
        posts = [w for w in self.world.writes if w[:2] == ("POST", ROUTES_PATH) and HOST in json.dumps(w)]
        self.assertEqual(len(posts), 1, "the resumed run found its route and did not create another")
        order = [(m, p.rsplit("/", 1)[1]) for m, p, _ in self.world.live_writes()]
        patches = [i for i, w in enumerate(order) if w == ("PATCH", CNAME_ID)]
        deleted = [i for i, w in enumerate(order) if w[0] == "DELETE"]
        self.assertEqual((len(patches), len(deleted)), (2, 1))
        self.assertLess(patches[1], deleted[0], "un-proxy and drain before the route goes")
        self.assertEqual(self.live(), before)


if __name__ == "__main__":
    unittest.main()
