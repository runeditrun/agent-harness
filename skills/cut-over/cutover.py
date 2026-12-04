#!/usr/bin/env python3
"""Move a name customers already use onto a company Worker, only on the owner's yes for this exact plan.

  cutover.py plan     --hostname H --zone Z --worker W --path /health --expect TEXT --primary-domain D --out DIR/plan.json
  cutover.py rehearse --plan P --label L      disposable copy of the name: switch, check, restore, remove
  cutover.py ask      --plan P                write the Today decision bound to the plan's digest (skills/decide asks it)
  cutover.py apply    --plan P                on that decision's yes only; resumes after an interruption
  cutover.py restore  --plan P                the way back; safe to repeat
  cutover.py status   --plan P

Preparation (plan, rehearse, ask) never writes at the name. CLOUDFLARE_API_TOKEN is the only credential read.
"""

import argparse
import contextlib
import fcntl
import json
import os
import shlex
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cf import Cloudflare, Refused, digest  # noqa: E402

SCHEMA = "rer-cutover-plan/1"
CLASS = "cutover"


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def say(message):
    print(message, flush=True)


# ---- the plan --------------------------------------------------------------------------------------------------

def seal(plan):
    plan = {k: v for k, v in plan.items() if k != "digest"}
    return {**plan, "digest": digest(plan)}


def load(path):
    plan = json.loads(Path(path).read_text())
    if plan.get("schema") != SCHEMA or seal(plan)["digest"] != plan.get("digest"):
        raise Refused("the plan file changed after it was sealed: make a new plan and ask again")
    return plan


def request_id(plan):
    return "cutover-" + plan["digest"][:16]


def route_steps(predecessor, hostname, worker, check, drain):
    addresses = [r for r in predecessor["records"] if r["type"] in ("A", "AAAA", "CNAME")]
    if not addresses:
        raise Refused("the name has no address record to move")
    if any(r["proxied"] for r in addresses) or predecessor["routes"] or predecessor["custom_domains"]:
        raise Refused("the route method needs a DNS-only name with no Worker route or custom domain on it")
    pattern = hostname + "/*"
    steps = [{"op": "route.create", "pattern": pattern, "script": worker},
             {"op": "check", "where": "edge preview, before any visitor moves", **check}]
    steps += [{"op": "dns.proxy", "record_id": r["id"], "type": r["type"], "before": False, "after": True} for r in addresses]
    steps += [{"op": "check", "where": "after the switch", **check}]
    way_back = [{"op": "dns.proxy", "record_id": r["id"], "type": r["type"], "before": True, "after": False, "ttl": r["ttl"]}
                for r in addresses]
    way_back += [{"op": "drain", "seconds": drain}, {"op": "route.delete", "pattern": pattern}]
    return steps, way_back


def make_plan(cf, args):
    hostname = args.hostname.lower().rstrip(".")
    domain = args.primary_domain.lower().rstrip(".")
    if not (hostname == domain or hostname.endswith("." + domain)):
        raise Refused(f"{hostname} is not under the Business's domain {domain}")
    zone = cf.zone(args.zone)
    predecessor = cf.observe(zone, hostname)
    check = {"path": args.path, "expect": args.expect, "tries": args.check_tries, "pause": args.check_pause}
    steps, way_back = route_steps(predecessor, hostname, args.worker, check, args.drain_seconds)
    return seal({"schema": SCHEMA, "created_at": now(), "primary_domain": domain, "hostname": hostname, "zone": zone,
                 "authority": {"token_id": cf.token_id(zone["account_id"])}, "method": "route", "worker": args.worker, "check": check,
                 "edge_name": cf.edge_name(zone["id"], hostname), "drain_seconds": args.drain_seconds,
                 "answer_valid_hours": args.answer_valid_hours, "predecessor": predecessor,
                 "steps": steps, "way_back": way_back, "rehearsal": None})


# ---- the journal -----------------------------------------------------------------------------------------------

class Journal:
    def __init__(self, path):
        self.path = Path(path)

    def events(self):
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text().splitlines() if line.strip()]

    def write(self, event, **fields):
        with self.path.open("a") as out:
            out.write(json.dumps({"t": now(), "event": event, **fields}) + "\n")
            out.flush()
            os.fsync(out.fileno())

    def has(self, event, **match):
        return any(e["event"] == event and all(e.get(k) == v for k, v in match.items()) for e in self.events())

    def last(self, event, **match):
        found = [e for e in self.events() if e["event"] == event and all(e.get(k) == v for k, v in match.items())]
        return found[-1] if found else None


def journal_for(plan_path, plan):
    return Journal(Path(plan_path).parent / f"journal-{plan['digest'][:16]}.jsonl")


@contextlib.contextmanager
def held(plan_path):
    with open(Path(plan_path).parent / ".cutover.lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refused("another run holds this name's cutover") from None
        yield


# ---- the go ----------------------------------------------------------------------------------------------------

def business_call(*words):
    command = shlex.split(os.environ.get("RER_BUSINESS_CALL", "rer business call")) + list(words)
    done = subprocess.run(command, capture_output=True, text=True, timeout=120)
    if done.returncode:
        raise Refused(f"the Business refused {words[0]}: {done.stderr.strip()[:300]}")
    return done.stdout


def the_go(plan):
    """The owner's own yes, on this Business, for this plan digest, still fresh. Always and covered never count."""
    handover = json.loads(business_call("read_handover", "--json"))
    if handover.get("stopped"):
        raise Refused("the Business is stopped")
    if (handover.get("primary_domain") or "").lower() != plan["primary_domain"]:
        raise Refused("this computer's Business is not the one the plan was made for")
    rid = request_id(plan)
    answers = [a for a in handover.get("decision_answers") or [] if a.get("request_id") == rid and a.get("class") == CLASS]
    if not answers:
        raise Refused(f"no answer yet for {rid}: nothing is changed before the owner's yes")
    answer = answers[0]
    if answer["answer"] != "yes":
        raise Refused(f"the answer for {rid} is {answer['answer']!r}; only the owner's own yes moves a live name")
    age = time.time() - datetime.fromisoformat(answer["at"].replace("Z", "+00:00")).timestamp()
    if age > plan["answer_valid_hours"] * 3600:
        raise Refused(f"the yes for {rid} is older than {plan['answer_valid_hours']} h: observe again and ask again")
    return {"request_id": rid, "decision_id": answer.get("id"), "answered_at": answer["at"], "session": answer.get("session")}


def the_authority(cf, plan):
    zone = cf.zone(plan["zone"]["name"])
    if zone != plan["zone"] or cf.token_id(zone["account_id"]) != plan["authority"]["token_id"]:
        raise Refused("this credential or zone is not the one the plan names")


# ---- running steps ---------------------------------------------------------------------------------------------

def edge_check(hostname, edge_name, path, expect, tries, pause):
    address = socket.getaddrinfo(edge_name, 443, socket.AF_INET)[0][4][0]
    last = ""
    for attempt in range(tries):
        with tempfile.NamedTemporaryFile() as body:
            done = subprocess.run(["curl", "-sS", "--max-time", "10", "--resolve", f"{hostname}:443:{address}",
                                   "-o", body.name, "-w", "%{http_code}", f"https://{hostname}{path}"],
                                  capture_output=True, text=True)
            text = Path(body.name).read_text(errors="replace")
        last = f"HTTP {done.stdout.strip() or '000'}"
        if done.stdout.strip() == "200" and expect in text:
            return last
        if attempt + 1 < tries:
            time.sleep(pause)
    raise Refused(f"https://{hostname}{path} through the edge did not answer as planned ({last})")


class Runner:
    def __init__(self, cf, plan, journal):
        self.cf, self.plan, self.journal = cf, plan, journal
        self.zone = plan["zone"]["id"]

    def record(self, record_id):
        found = [r for r in self.cf.records(self.zone, self.plan["hostname"]) if r["id"] == record_id]
        if not found:
            raise Refused(f"record {record_id} is gone from the name")
        return found[0]

    def route(self, pattern):
        return next((r for r in self.cf.routes(self.zone, self.plan["hostname"]) if r["pattern"] == pattern), None)

    def step(self, phase, index, step):
        """One step, checked against the live state first, so a rerun neither repeats nor skips a write."""
        key = {"phase": phase, "step": index}
        if self.journal.has("done", **key):
            return
        self.journal.write("intent", **key, op=step["op"])
        op = step["op"]
        if op == "route.create":
            existing = self.route(step["pattern"])
            if existing and existing.get("script") != step["script"]:
                raise Refused(f"another Worker took {step['pattern']}")
            route_id = existing["id"] if existing else self.cf.route_create(self.zone, step["pattern"], step["script"])
            self.journal.write("done", **key, op=op, route_id=route_id, resumed=bool(existing))
        elif op == "route.delete":
            existing = self.route(step["pattern"])
            if existing:
                self.cf.route_delete(self.zone, existing["id"])
            self.journal.write("done", **key, op=op, route_id=existing and existing["id"], resumed=not existing)
        elif op == "dns.proxy":
            current = self.record(step["record_id"])
            if bool(current.get("proxied")) == step["after"] and ("ttl" not in step or current["ttl"] == step["ttl"]):
                self.journal.write("done", **key, op=op, resumed=True)
                return
            if bool(current.get("proxied")) != step["before"] and phase == "apply":
                raise Refused(f"record {step['record_id']} changed outside this plan")
            self.cf.proxy(self.zone, step["record_id"], step["after"], step.get("ttl"))
            self.journal.write("done", **key, op=op, proxied=step["after"])
        elif op == "check":
            answered = edge_check(self.plan["hostname"], self.plan["edge_name"], step["path"], step["expect"],
                                  step["tries"], step["pause"])
            self.journal.write("done", **key, op=op, answered=answered)
        elif op == "drain":
            flipped = self.journal.last("done", phase="apply", op="dns.proxy")
            unproxied = self.journal.last("done", phase="restore", op="dns.proxy")
            if flipped and unproxied:
                started = datetime.fromisoformat(unproxied["t"].replace("Z", "+00:00")).timestamp()
                wait = started + step["seconds"] - time.time()
                if wait > 0:
                    say(f"draining edge answers for {int(wait)} s before the route goes")
                    time.sleep(wait)
            self.journal.write("done", **key, op=op, waited=bool(flipped))
        else:
            raise Refused(f"unknown step {op}")

    def forward(self):
        for index, step in enumerate(self.plan["steps"]):
            self.step("apply", index, step)

    def back(self):
        self.journal.write("restore-start")
        for index, step in enumerate(self.plan["way_back"]):
            self.step("restore", index, step)
        after = self.cf.observe(self.plan["zone"], self.plan["hostname"])
        same = after["digest"] == self.plan["predecessor"]["digest"]
        self.journal.write("restored", predecessor_digest=after["digest"], matches=same)
        if not same:
            raise Refused("restored, but the name does not read back exactly as it was observed: compare in the journal")


# ---- commands --------------------------------------------------------------------------------------------------

def apply(cf, plan, plan_path):
    journal = journal_for(plan_path, plan)
    if journal.has("restored") or journal.has("restore-start"):
        raise Refused("this plan was already used and put back; a new move needs a new plan and a new yes")
    if journal.has("applied"):
        raise Refused("this plan is already applied")
    the_authority(cf, plan)
    go = the_go(plan)
    if not journal.has("go"):
        live = cf.observe(plan["zone"], plan["hostname"])
        if live["digest"] != plan["predecessor"]["digest"]:
            raise Refused("the name changed since it was observed for this plan: nothing was written; plan and ask again")
        journal.write("go", **go)
    runner = Runner(cf, plan, journal)
    try:
        runner.forward()
    except Refused as failure:
        journal.write("failed", reason=str(failure))
        say(f"failed: {failure}; putting the name back")
        runner.back()
        raise
    journal.write("applied", observed=cf.observe(plan["zone"], plan["hostname"])["digest"])
    say(f"applied {plan['hostname']} → {plan['worker']} under {go['request_id']}")


def restore(cf, plan, plan_path):
    journal = journal_for(plan_path, plan)
    if journal.has("restored"):
        say("already put back")
        return
    if not journal.has("go"):
        raise Refused("nothing was applied under this plan")
    the_authority(cf, plan)
    Runner(cf, plan, journal).back()
    say(f"put back {plan['hostname']}: it reads exactly as observed before the move")


def rehearse(cf, plan, plan_path, label):
    """The same steps on a disposable copy of the name (same records, same Worker), then its way back and removal."""
    if journal_for(plan_path, plan).events():
        raise Refused("the plan already has a live journal")
    copy = f"{label}.{plan['zone']['name']}"
    if cf.observe(plan["zone"], copy)["records"] or cf.routes(plan["zone"]["id"], copy):
        raise Refused(f"{copy} is in use; a rehearsal needs an unused name")
    created = []
    try:
        for record in plan["predecessor"]["records"]:
            body = {"type": record["type"], "name": copy, "ttl": record["ttl"], "proxied": False}
            body.update({"data": record["data"]} if "data" in record else {"content": record["content"]})
            created.append(cf.record_create(plan["zone"]["id"], body))
        before = cf.observe(plan["zone"], copy)
        steps, way_back = route_steps(before, copy, plan["worker"], plan["check"], plan["drain_seconds"])
        trial = {**plan, "hostname": copy, "predecessor": before, "steps": steps, "way_back": way_back}
        journal = Journal(Path(plan_path).parent / f"rehearsal-{label}.jsonl")
        runner = Runner(cf, trial, journal)
        started = time.time()
        try:
            runner.forward()
        finally:
            switched = time.time()
            runner.back()
        restored = time.time()
        result = {"hostname": copy, "result": "passed", "started_at": journal.events()[0]["t"], "finished_at": now(),
                  "forward_seconds": round(switched - started, 1), "restore_seconds": round(restored - switched, 1),
                  "journal_digest": digest(journal.events())}
    except Refused as failure:
        result = {"hostname": copy, "result": "failed", "reason": str(failure), "finished_at": now()}
    finally:
        for record_id in created:
            cf.record_delete(plan["zone"]["id"], record_id)
    if cf.observe(plan["zone"], copy)["records"]:
        raise Refused(f"the rehearsal copy {copy} was not fully removed")
    sealed = seal({**plan, "rehearsal": result})
    Path(plan_path).write_text(json.dumps(sealed, indent=1) + "\n")
    say(f"rehearsal {result['result']} on {copy}; plan digest now {sealed['digest'][:16]}")
    if result["result"] != "passed":
        raise Refused(result["reason"])


def ask(plan, plan_path):
    """Write the plan's Today decision; the agent records and reports it the decide way (ledger, daily cap, guard)."""
    rehearsal = plan.get("rehearsal") or {}
    if rehearsal.get("result") != "passed":
        raise Refused("rehearse the plan first: a card is asked only for a rehearsed move")
    host, short = plan["hostname"], plan["digest"][:8]
    need = {"kind": "decision", "class": CLASS, "request_id": request_id(plan),
            "words": f"Move {host} to {plan['worker']} now? Plan {short}: rehearsed, switched in "
                     f"{rehearsal['forward_seconds']:.0f} s and back in {rehearsal['restore_seconds']:.0f} s.",
            "action": f"Move {host}"[:60],
            "because": "Customers use this address today, so only you can approve moving it.",
            "default": "Move it, because the rehearsal switched and came back with every check passing."}
    need_file = Path(plan_path).parent / f"need-{plan['digest'][:16]}.json"
    need_file.write_text(json.dumps(need, indent=1) + "\n")
    say(json.dumps({"request_id": need["request_id"], "need_file": str(need_file),
                    "then": ["python3 -I pack/skills/decide/answers.py RECORD asked " + str(need_file),
                             f"rer business call session.report --session <session> --state working "
                             f"--words 'Ready to move {host}; waiting for your yes on Today.' --need @{need_file}"]}))


def status(plan, plan_path):
    events = journal_for(plan_path, plan).events()
    state = next((e["event"] for e in reversed(events) if e["event"] in ("go", "applied", "failed", "restored")), "prepared")
    say(json.dumps({"hostname": plan["hostname"], "request_id": request_id(plan), "state": state,
                    "rehearsal": (plan.get("rehearsal") or {}).get("result"), "events": len(events)}))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["plan", "rehearse", "ask", "apply", "restore", "status"])
    parser.add_argument("--plan")
    parser.add_argument("--hostname")
    parser.add_argument("--zone")
    parser.add_argument("--worker")
    parser.add_argument("--path", default="/")
    parser.add_argument("--expect")
    parser.add_argument("--primary-domain")
    parser.add_argument("--out")
    parser.add_argument("--label")
    parser.add_argument("--drain-seconds", type=int, default=360)
    parser.add_argument("--answer-valid-hours", type=int, default=24)
    parser.add_argument("--check-tries", type=int, default=12)
    parser.add_argument("--check-pause", type=float, default=5)
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            if Path(args.out).exists():
                raise Refused(f"{args.out} exists: a plan is never overwritten; give the new plan its own folder")
            plan = make_plan(Cloudflare(), args)
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(json.dumps(plan, indent=1) + "\n")
            say(f"planned {plan['hostname']}: predecessor {plan['predecessor']['digest'][:16]}, plan {plan['digest'][:16]}")
            return 0
        plan = load(args.plan)
        if args.command in ("ask", "status"):
            (ask(plan, args.plan) if args.command == "ask" else status(plan, args.plan))
            return 0
        with held(args.plan):
            cf = Cloudflare()
            if args.command == "rehearse":
                rehearse(cf, plan, args.plan, args.label)
            elif args.command == "apply":
                apply(cf, plan, args.plan)
            else:
                restore(cf, plan, args.plan)
        return 0
    except Refused as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
