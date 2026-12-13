"""Managed domain work under the manager pass lock. Only Business can verify the dedicated consent."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile

STATE = Path("passes/domain-work.json")
CREATE = "cloudflare_dns_create"
PROVE = "business.domain.prove"
GRANT = r"[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}"
FINAL = {"signing_ready", "signing_refused", "business_dns_name_exists", "managed_sender_dns_review",
         "business_dns_creation_unconfirmed"}
RECHECK = {"txt_pending", "signing_pending", "tools_unavailable", "policy_unavailable", "held",
           "manager_review", "grant_unavailable"}
REFUSALS = {"business_dns_connect_required", "business_dns_zone_edit_unavailable", "business_dns_zone_unavailable",
            "business_dns_ownership_unconfirmed", "business_dns_authority_changed", "business_dns_name_unconfirmed",
            "business_dns_creation_refused", "managed_sender_proof_unconfirmed", "managed_sender_provider_permission",
            "managed_sender_not_configured", "managed_sender_dns_review", "business_dns_name_exists",
            "business_dns_creation_unconfirmed", "business_domain_proof_required", "managed_sender_domain_unconfirmed"}


class Wait(Exception):
    pass


def signing_mismatch(data, domain):
    fields = ("record_name", "existing_target", "required_target")
    if set(data) - {"message"} != {"state", "code", *fields} or not isinstance(data.get("message", ""), str):
        return
    if not all(isinstance(data[k], str) and len(data[k]) <= 253 for k in fields):
        return
    record, existing, required = (data[k] for k in fields)
    label = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
    if "." not in domain or not all(map(label.fullmatch, domain.split("."))) or not record.endswith("." + domain):
        return
    host = record[:-len(domain) - 1]
    dkim = re.fullmatch(label.pattern + r"\._domainkey", host)
    if not dkim and not re.fullmatch(r"em[0-9]{1,61}", host):
        return
    if existing == required or "." not in existing or not all(
            part == "_domainkey" or label.fullmatch(part) for part in existing.split(".")):
        return
    parts = required.split(".")
    if not required.endswith(".sendgrid.net") or not all(
            label.fullmatch(part) or (dkim and i == 1 and part == "_domainkey" and len(parts) >= 5)
            for i, part in enumerate(parts)):
        return
    return {key: data[key] for key in fields}


def allowed(session, command, step):
    if not re.fullmatch(r"manager-\d{8}T\d{6}Z", session):
        return False
    if step == "txt":
        return command == f"rer business call {PROVE} --method txt --json"
    return step in ("proof", "signing") and re.fullmatch(
        rf"rer business call {CREATE} --grant-id {GRANT} --purpose {step} --json", command)


def capabilities(response, signing_only):
    tools = response["tools"]

    def accepts(name, field, value):
        schema, = [t["inputSchema"] for t in tools if t["name"] == name]
        args = schema["properties"]
        return (schema["additionalProperties"] is False and isinstance(args[field]["enum"], list)
                and value in args[field]["enum"]
                and set(schema["required"]) <= ({"grant_id", "purpose"} if name == CREATE else {"method"})
                and (name != CREATE or "grant_id" in args))

    if not signing_only and not (accepts(CREATE, "purpose", "proof") and accepts(PROVE, "method", "txt")):
        raise Wait("tools_unavailable")
    return accepts(CREATE, "purpose", "signing")


def authority(handover, scope):
    if handover.get("stopped") is not False:
        raise Wait("stopped")
    domain = handover["primary_domain"]
    site = hashlib.sha256(json.dumps(domain, ensure_ascii=False).encode()).hexdigest()
    answers = [row["at"] for row in handover["wake"] if row["reason"] == "owner_answer"]
    if (handover["hosting"] != "managed" or not domain or site != scope["site"] or answers != [scope["at"]]
            or handover["website"]["address"] != "https://" + domain or not handover["website"]["read_by_start"]):
        raise Wait("site_or_answer_changed")
    grant, = [g for g in handover["grants"] if g["state"] != "revoked"]
    handoff, = handover["hand_off"]
    if (grant["state"] != "approved" or grant["transport"] != "managed_proxy" or grant["gap"] is not None
            or grant["revoked_at"] is not None or not re.fullmatch(GRANT, grant["id"])
            or handoff["grant_id"] != grant["id"] or handoff["state"] != "approved"):
        raise Wait("grant_unavailable")
    permissions = grant["permissions"]
    if (not isinstance(permissions, list) or not permissions
            or not all(isinstance(v, str) and v.strip() for v in (grant["executor_id"], grant["account_id"], *permissions))):
        raise Wait("grant_unavailable")
    pairing = [grant["id"], grant["executor_id"], grant["account_id"], permissions]
    if hashlib.sha256(canonical(pairing)).hexdigest() != scope["pairing"]:
        raise Wait("grant_changed")
    return domain, grant["id"]


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


DEFAULT = canonical({
    "schema": "rer-agent-policy/1", "catalogue": "rer-agent-classes/1", "spend": {"none": True},
    "rules": [
        {"id": "company-tools", "class": "*", "do": "autonomous"},
        {"id": "payment", "class": "money", "do": "approval", "approver": ["role:owner"], "wait": "P1D"},
        {"id": "provider-consent", "class": "gated", "do": "blocked"},
    ],
})


def positive_integer(value):
    return type(value) is int and 0 < value < 2**53


def current_policy(data):
    # The paired Business supplies the effective policy. Recorded and confirmed
    # defaults permit the same work. Any different rules, including a DNS hold,
    # leave this narrow path closed.
    seq, revision = data["seq"], data["revision"]
    if not positive_integer(seq) or canonical(data["policy"]) != DEFAULT or not isinstance(data["adoptions"], list):
        raise Wait("policy_unavailable")
    if revision is None:
        return seq, None
    if not positive_integer(revision["revision"]) or revision["document_sha256"] != hashlib.sha256(DEFAULT).hexdigest():
        raise Wait("policy_unavailable")
    return seq, revision["revision"]


def reconcile(scope, session, record, requested):
    if STATE.is_symlink():
        return
    old = json.loads(STATE.read_text()) if STATE.exists() else {}
    recover = old.get("result") == "uncertain"
    if recover:
        # An answer stays in the handover after its wake is consumed. A later
        # answer can advance that cursor, but cannot replace the approved pairing.
        if (old.get("stage") != "signing" or old.get("reason") != "owner_answer"
                or old.get("published") is not True or old.get("proved") is not True
                or not scope.get("pairing") or old.get("pairing") != scope["pairing"]
                or old.get("site") != scope["site"] or not re.fullmatch(r"[0-9a-f]{64}", str(old.get("input")))
                or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", str(old.get("at")))
                or old["at"] > scope["at"] or (old["at"] == scope["at"] and old.get("input") != scope["input"])
                or not re.fullmatch(r"manager-\d{8}T\d{6}Z", str(old.get("session"))) or session <= old["session"]):
            return
    elif old.get("site") == scope["site"]:
        if old["result"] in FINAL:
            return
        if old["input"] == scope["input"] and (old["day"] == scope["day"] or old["result"] not in RECHECK):
            return
    state = dict(scope, reason="owner_answer", session=session, stage="review")
    state.pop("private_cname_mismatch", None)
    if recover:
        state["proved"] = True
    if old.get("site") == scope["site"] and old.get("published"):
        state["published"] = True

    def save(result):
        state.update(result=result, time=datetime.now(timezone.utc).isoformat())
        with tempfile.NamedTemporaryFile(mode="w", dir=STATE.parent, delete=False) as staged:
            json.dump(state, staged)
        os.replace(staged.name, STATE)

    def call(*args, step=None):
        guard = Guard(Path.cwd(), record, session)
        argv = ["business", *args, "--json"]
        if guard.command("rer " + " ".join(argv), Path.cwd(), domain_step=step):
            raise Wait("held")
        if step:
            if guard.sources.denied(domain, Path.cwd()):
                raise Wait("held")
            state["stage"] = step
            state.setdefault("first", {"action": step, "time": datetime.now(timezone.utc).isoformat()})
            save("uncertain")
        reply = subprocess.run([os.environ["RER_STARTER_NODE"], os.environ["RER_STARTER_RER"], *argv],
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=45)
        data = json.loads(reply.stdout)
        if not isinstance(data, dict):
            raise Wait(failure)
        if (reply.returncode or "code" in data or "status" in data or "http_status" in data
                or data.get("state") == "refused"):
            code = data.get("code")
            if step == "signing":
                if reply.returncode == 1 and data.get("state") == "refused" and code == "business_dns_name_exists":
                    mismatch = signing_mismatch(data, domain)
                    if mismatch:
                        state["private_cname_mismatch"] = mismatch
                # The CLI returns only the HTTP status for a failed transport.
                if reply.returncode and set(data) == {"http_status"} and data["http_status"] in range(500, 600):
                    raise Wait("uncertain")
                if not isinstance(code, str) or code not in REFUSALS:
                    raise Wait("signing_refused")
            raise Wait(code if code in REFUSALS else failure)
        return data

    failure = "held"
    try:
        if not os.environ.get("RER_STARTER_SETTINGS") or not Path("passes/.lock").is_dir():
            raise Wait("held")
        if not recover and not requested:
            raise Wait("manager_review")
        Guard = runpy.run_path(str(Path(__file__).with_name("pass-guard.py")))["Guard"]
        failure = "tools_unavailable"
        signing = capabilities(call("tools"), recover)
        head = None
        # Signing itself verifies current TXT proof and adopts matching records.
        # Never publish or persist a proof to recover a lost signing response.
        steps = ("signing",) if recover else ("proof", "txt", "signing")
        for step in steps:
            if step == "proof" and state.get("published"):
                continue
            if step == "signing" and not signing:
                raise Wait("tools_unavailable")
            failure = "policy_unavailable"
            current = current_policy(call("call", "read_policy"))
            if head is not None and current != head:
                raise Wait(failure)
            head = current
            failure = "grant_unavailable"
            domain, grant = authority(call("call", "read_handover"), scope)
            failure = "uncertain"
            if step == "txt":
                result = call("call", PROVE, "--method", "txt", step=step)["proof"]
                if result["domain"] != domain or result["method"] != "txt" or result["proved"] is not True:
                    raise Wait("txt_pending")
                state["proved"] = True
            else:
                reply = call("call", CREATE, "--grant-id", grant, "--purpose", step, step=step)
                result = reply["state"]
                if step == "signing" and result in ("signing_ready", "signing_pending"):
                    if recover and (set(reply) != {"state", "added"} or type(reply["added"]) is not int
                                    or not 0 <= reply["added"] <= 3):
                        raise Wait("uncertain")
                    save(result)
                    return
                if step != "proof" or result != "completed":
                    raise Wait("uncertain")
                state["published"] = True
    except Wait as wait:
        failure = str(wait)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError):
        pass
    # A failed preflight must not turn the reserved signing step into new work.
    if not recover or state["stage"] == "signing":
        save(failure)
