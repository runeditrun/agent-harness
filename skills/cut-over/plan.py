"""The cutover plan submitted for the owner’s decision and the identity bound to its local operations."""

import json
import math
from datetime import datetime, timezone
from pathlib import Path

from cf import Refused, digest

SCHEMA = "rer-cutover-plan/1"


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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


def seconds(value):
    """Keep whole seconds integral on the wire even when argparse or round returned a float."""
    if not math.isfinite(value) or value < 0:
        raise Refused("seconds must be finite and nonnegative")
    return int(value) if value == int(value) and value <= 2**53 - 1 else value


def grant_binding(cf, zone):
    return digest(["rer-cutover-scoped-identity/1", zone, cf.token_id(zone["account_id"])])


def the_authority(cf, plan):
    zone = cf.zone(plan["zone"]["name"])
    if zone != plan["zone"] or grant_binding(cf, zone) != plan.get("grant_binding"):
        raise Refused("this credential or zone differs from the one bound to the plan")


def make_plan(cf, args):
    hostname = args.hostname.lower().rstrip(".")
    domain = args.primary_domain.lower().rstrip(".")
    if not (hostname == domain or hostname.endswith("." + domain)):
        raise Refused(f"{hostname} is not under the Business's domain {domain}")
    zone = cf.zone(args.zone)
    predecessor = cf.observe(zone, hostname)
    check = {"path": args.path, "expect": args.expect, "tries": args.check_tries, "pause": seconds(args.check_pause)}
    steps, way_back = route_steps(predecessor, hostname, args.worker, check, args.drain_seconds)
    return seal({"schema": SCHEMA, "created_at": now(), "primary_domain": domain, "hostname": hostname, "zone": zone,
                 "grant_binding": grant_binding(cf, zone), "method": "route", "worker": args.worker, "check": check,
                 "edge_name": cf.edge_name(zone["id"], hostname), "drain_seconds": args.drain_seconds,
                 "answer_valid_hours": args.answer_valid_hours, "predecessor": predecessor,
                 "steps": steps, "way_back": way_back, "rehearsal": None})
