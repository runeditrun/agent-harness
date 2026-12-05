"""Cloudflare reads and the few writes a name's cutover makes. The token comes from CLOUDFLARE_API_TOKEN only."""

import hashlib
import json
import math
from decimal import Decimal
import os
import urllib.error
import urllib.parse
import urllib.request


class Refused(Exception):
    """A gate or the provider refused; nothing further is written by the caller."""


def canonical(value):
    """The report validator orders keys by UTF-16 and spells numbers as JavaScript does."""
    if isinstance(value, dict):
        keys = sorted(value, key=lambda key: key.encode("utf-16-be", "surrogatepass"))
        return "{" + ",".join(canonical(key) + ":" + canonical(value[key]) for key in keys) + "}"
    if isinstance(value, list):
        return "[" + ",".join(canonical(item) for item in value) + "]"
    if type(value) is int and abs(value) > 2**53 - 1:
        raise Refused("an integer in the plan exceeds the report validator's safe range")
    if isinstance(value, float):
        if not math.isfinite(value):
            raise Refused("the plan contains a non-finite number")
        if value == 0:
            return "0"
        # Both runtimes choose the shortest round-tripping significand. Their
        # fixed/exponent cutoffs and the leading zero in an exponent differ.
        shortest = repr(value)
        if 1e-6 <= abs(value) < 1e21:
            fixed = format(Decimal(shortest), "f")
            return fixed.rstrip("0").rstrip(".") if "." in fixed else fixed
        mantissa, exponent = shortest.split("e")
        return f"{mantissa}e{int(exponent):+d}"
    return json.dumps(value, ensure_ascii=True, allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


class Cloudflare:
    def __init__(self):
        self.base = os.environ.get("CLOUDFLARE_API_BASE", "https://api.cloudflare.com/client/v4").rstrip("/")
        self.token = os.environ.get("CLOUDFLARE_API_TOKEN", "")
        if not self.token:
            raise Refused("CLOUDFLARE_API_TOKEN is not set: run under the Business grant or the owner's scoped token file")

    def call(self, method, path, body=None, quiet=False):
        request = urllib.request.Request(self.base + path, method=method,
                                         data=None if body is None else json.dumps(body).encode(),
                                         headers={"Authorization": "Bearer " + self.token,
                                                  "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            try:
                answer = json.load(error)
            except ValueError:
                answer = {}
            if quiet:
                return answer
            codes = [e.get("code") for e in answer.get("errors") or []]
            raise Refused(f"Cloudflare refused {method} {path.split('?')[0]}: HTTP {error.code} {codes}") from None

    def zone(self, name):
        found = self.call("GET", "/zones?" + urllib.parse.urlencode({"name": name}))["result"]
        if len(found) != 1:
            raise Refused(f"zone {name} is not visible to this credential")
        return {"id": found[0]["id"], "name": found[0]["name"], "account_id": found[0]["account"]["id"]}

    def token_id(self, account_id):
        """The credential's own id: user tokens verify at /user, account-owned tokens at their account."""
        for path in ("/user/tokens/verify", f"/accounts/{account_id}/tokens/verify"):
            answer = self.call("GET", path, quiet=True)
            if answer.get("success") and answer["result"].get("status") == "active":
                return answer["result"]["id"]
        raise Refused("the credential could not be identified as an active token")

    def records(self, zone_id, hostname):
        answer = self.call("GET", f"/zones/{zone_id}/dns_records?" + urllib.parse.urlencode({"name": hostname, "per_page": 100}))
        if (answer.get("result_info") or {}).get("total_pages", 1) > 1:
            raise Refused("more records at the name than one page")
        return answer["result"]

    def routes(self, zone_id, hostname):
        return [r for r in self.call("GET", f"/zones/{zone_id}/workers/routes")["result"]
                if r["pattern"].split("/", 1)[0] == hostname]

    def domains(self, account_id, zone_id, hostname):
        answer = self.call("GET", f"/accounts/{account_id}/workers/domains?" + urllib.parse.urlencode({"zone_id": zone_id}))
        return [d for d in answer["result"] if d["hostname"] == hostname]

    def observe(self, zone, hostname):
        """Everything at the name that decides what a visitor reaches, normalised, with its digest."""
        records = sorted(({"id": r["id"], "type": r["type"], "name": r["name"], "content": r["content"],
                           "proxied": bool(r.get("proxied")), "ttl": r["ttl"],
                           **({"data": r["data"]} if r.get("data") and r["type"] not in ("A", "AAAA", "CNAME") else {})}
                          for r in self.records(zone["id"], hostname)), key=lambda r: (r["type"], r["content"], r["id"]))
        routes = sorted(({"id": r["id"], "pattern": r["pattern"], "script": r.get("script")}
                         for r in self.routes(zone["id"], hostname)), key=lambda r: r["pattern"])
        domains = sorted(({"id": d["id"], "hostname": d["hostname"], "service": d.get("service")}
                          for d in self.domains(zone["account_id"], zone["id"], hostname)), key=lambda d: d["id"])
        state = {"hostname": hostname, "records": records, "routes": routes, "custom_domains": domains}
        return {**state, "digest": digest(state)}

    def route_create(self, zone_id, pattern, script):
        return self.call("POST", f"/zones/{zone_id}/workers/routes", {"pattern": pattern, "script": script})["result"]["id"]

    def route_delete(self, zone_id, route_id):
        self.call("DELETE", f"/zones/{zone_id}/workers/routes/{route_id}")

    def proxy(self, zone_id, record_id, proxied, ttl=None):
        body = {"proxied": proxied, **({"ttl": ttl} if ttl is not None else {})}
        return self.call("PATCH", f"/zones/{zone_id}/dns_records/{record_id}", body)["result"]

    def record_create(self, zone_id, record):
        return self.call("POST", f"/zones/{zone_id}/dns_records", record)["result"]["id"]

    def record_delete(self, zone_id, record_id):
        self.call("DELETE", f"/zones/{zone_id}/dns_records/{record_id}")

    def edge_name(self, zone_id, hostname):
        """A proxied name in the same zone: its addresses are the edge that will answer for the hostname."""
        answer = self.call("GET", f"/zones/{zone_id}/dns_records?proxied=true&per_page=20")["result"]
        names = [r["name"] for r in answer if r["type"] in ("A", "AAAA", "CNAME") and r["name"] != hostname]
        if not names:
            raise Refused("the zone has no proxied name to preview through")
        return sorted(names, key=len)[0]
