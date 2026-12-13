"""One manager request under the pass lock. Only Business can verify the dedicated consent."""
from base64 import urlsafe_b64decode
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
# A lost answer is never permission to retry an addition.
FINAL = {"signing_ready", "uncertain", "business_dns_name_exists", "managed_sender_dns_review",
         "business_dns_creation_unconfirmed"}
RECHECK = {"txt_pending", "signing_pending", "tools_unavailable", "policy_unavailable", "held",
           "manager_review", "grant_unavailable"}
REFUSALS = {"business_dns_connect_required", "business_dns_zone_edit_unavailable", "business_dns_zone_unavailable",
            "business_dns_ownership_unconfirmed", "business_dns_authority_changed", "business_dns_name_unconfirmed",
            "business_dns_creation_refused", "managed_sender_proof_unconfirmed", "managed_sender_provider_permission",
            "managed_sender_not_configured", "managed_sender_dns_review", "business_dns_name_exists",
            "business_dns_creation_unconfirmed"}


class Wait(Exception):
    pass


def allowed(session, command, step):
    if not re.fullmatch(r"manager-\d{8}T\d{6}Z", session):
        return False
    if step == "txt":
        return command == f"rer business call {PROVE} --method txt --json"
    return step in ("proof", "signing") and re.fullmatch(
        rf"rer business call {CREATE} --grant-id {GRANT} --purpose {step} --json", command)


def capabilities(response):
    tools = response["tools"]

    def accepts(name, field, value):
        schema, = [t["inputSchema"] for t in tools if t["name"] == name]
        args = schema["properties"]
        return (schema["additionalProperties"] is False and isinstance(args[field]["enum"], list)
                and value in args[field]["enum"]
                and set(schema["required"]) <= ({"grant_id", "purpose"} if name == CREATE else {"method"})
                and (name != CREATE or "grant_id" in args))

    return (accepts(CREATE, "purpose", "proof"),
            accepts(PROVE, "method", "txt"), accepts(CREATE, "purpose", "signing"))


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


def signed_fields(revision):
    # Check consistency of the projected fields. This is not a local trust root.
    token = revision["signature"]
    if not re.fullmatch(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]{86}", token):
        return False
    header, payload, _ = token.split(".")
    header = json.loads(urlsafe_b64decode(header + "=="))
    payload = json.loads(urlsafe_b64decode(payload + "=="))
    # The issuer floors iat to seconds. A historical approval may use a zone offset or omit fractions.
    seconds = re.sub(r"\.[0-9]+(?=Z$|[+-][0-9]{2}:[0-9]{2}$)", "", revision["confirmed_at"])
    at = datetime.strptime(seconds, "%Y-%m-%dT%H:%M:%S%z")
    return (header["alg"] == "ES256" and header["typ"] == "rer-agent-policy-revision+jwt"
            and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", header["kid"])
            and type(payload["v"]) is int and payload["v"] == 1
            and payload["catalogue"] == "rer-agent-classes/1" and payload["iat"] == int(at.timestamp())
            and all(isinstance(payload[k], str) and payload[k].strip() for k in ("business", "iss", "confirmed_by"))
            and positive_integer(payload["revision"])
            and all(payload[k] == revision[k] for k in ("revision", "document_sha256", "confirmed_by", "confirmed_at")))


def current_policy(data):
    # Only the paired Business can verify the signature, owner, Business and current control head.
    # Consume its attestation on this read only. An app adoption or a signed blob alone says nothing.
    seq, revision = data["seq"], data["revision"]
    if not positive_integer(seq) or canonical(data["policy"]) != DEFAULT or not isinstance(data["adoptions"], list):
        raise Wait("policy_unavailable")
    if revision is None:  # Recorded approval before first delivery.
        return seq, None
    if (revision["verified_default"] is not True or not positive_integer(revision["revision"])
            or revision["document_sha256"] != hashlib.sha256(DEFAULT).hexdigest()
            or not signed_fields(revision)):
        raise Wait("policy_unavailable")
    return seq, revision["revision"], hashlib.sha256(revision["signature"].encode()).hexdigest()


def reconcile(scope, session, record, requested):
    old = json.loads(STATE.read_text()) if STATE.exists() else {}
    if old.get("site") == scope["site"]:
        if old["result"] in FINAL:
            return
        if old["input"] == scope["input"] and (old["day"] == scope["day"] or old["result"] not in RECHECK):
            return
    state = dict(scope, reason="owner_answer", session=session, stage="review")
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
        if reply.returncode or "code" in data or "status" in data:
            code = data.get("code")
            raise Wait(code if code in REFUSALS else failure)
        return data

    failure = "held"
    try:
        if not os.environ.get("RER_STARTER_SETTINGS") or not Path("passes/.lock").is_dir():
            raise Wait("held")
        if not requested:
            raise Wait("manager_review")
        Guard = runpy.run_path(str(Path(__file__).with_name("pass-guard.py")))["Guard"]
        failure = "tools_unavailable"
        proof, txt, signing = capabilities(call("tools"))
        if not proof or not txt:
            raise Wait(failure)
        head = None
        for step in ("proof", "txt", "signing"):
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
                result = call("call", CREATE, "--grant-id", grant, "--purpose", step, step=step)["state"]
                if step == "signing" and result in ("signing_ready", "signing_pending"):
                    save(result)
                    return
                if step != "proof" or result != "completed":
                    raise Wait("uncertain")
                state["published"] = True
    except Wait as wait:
        save(str(wait))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError):
        save(failure)
