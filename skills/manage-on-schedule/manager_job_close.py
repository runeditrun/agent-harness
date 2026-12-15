"""A filed job's one terminal: its own outcome, one claimed silent close, and the Business's answer to it.

The runner that started the job closes it once (manager-job.py close):

1. Local outcome. The agent's file passes/<pass id>.job.json, exactly {job, pass, outcome, words} with each key once,
   must name this job and pass and say "done", and the pass must have exited 0. Anything else holds the job.
2. Read first. The Business must answer that Stop is clear and that this executor's session for the pass is open.
   Otherwise nothing is written: Stop wins.
3. Claim. closing.json, created once with fsync, holds exactly what will be sent. Once it exists the close is spent:
   no runner, starter, restart or return ever sends again.
4. One silent session.report for the pass's own session (finished, or stopped when held), with no tools and no need.
5. terminal.json, created once: closed only when the outcome is done and the Business accepted finished for the same
   session and state with a real reported_at. Every other end is held, with the remote result explicit: not_sent,
   refused, unconfirmed (lost, unreadable or wrong answer, or an interrupted send) or accepted.

After the run, every terminal keeps the attempt's own redacted usage finding (`usage`, written by agent_pool.py --only
from the CLI's output pipe): the models that worked, mixed or incomplete, and how the attempt ended, interruptions
included. It is a report about the run and never gates the close. It is `verified` only when the closing runner holds
the digest the pool printed on its own stdout, which no process of the pass can reach; a terminal written without that
runner reads the file as `unverified`.
"""

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess

import manager_job
from manager_job import Refused


EVIDENCE_FIELDS = {"job", "pass", "outcome", "words"}
EVIDENCE_MAX = 4096
USAGE_MAX = 1 << 20
DIGEST = re.compile(r"[0-9a-f]{64}")
WORDS_MAX = 200
INSTANT = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.([0-9]{1,6}))?"
                     r"(?:Z|([+-])([0-9]{2}):([0-9]{2}))")
CALL_SECONDS = 30
WORDS = {"finished": "Your manager finished this pass.", "stopped": "Your manager held this pass's job for review."}


def instant(value):
    """One real instant, as the Business stamps reported_at: every field in range, a real zone (-00:00 is unknown,
    RFC 3339 4.3), no leap second, and nothing a Python 3.9 datetime would round."""
    found = INSTANT.fullmatch(value) if isinstance(value, str) else None
    if not found:
        return False
    year, month, day, hour, minute, second, fraction, sign, zone_hours, zone_minutes = found.groups()
    zone = timezone.utc
    if sign:
        if int(zone_hours) > 23 or int(zone_minutes) > 59 or (sign == "-" and zone_hours == zone_minutes == "00"):
            return False
        offset = timedelta(hours=int(zone_hours), minutes=int(zone_minutes))
        zone = timezone(-offset if sign == "-" else offset)
    try:
        datetime(int(year), int(month), int(day), int(hour), int(minute), int(second),
                 int((fraction or "0").ljust(6, "0")), tzinfo=zone)
    except ValueError:
        return False
    return True


def evidence_path(company, pass_id):
    return company / "passes" / f"{pass_id}.job.json"


def evidence(company, job, pass_id):
    """The agent's outcome ("done" or "held") with its digest, or Refused(evidence_absent | evidence_invalid)."""
    path = evidence_path(company, pass_id)
    if not path.exists() and not path.is_symlink():
        raise Refused("evidence_absent")
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > EVIDENCE_MAX:
            raise ValueError
        raw = path.read_bytes()
        value = json.loads(raw, object_pairs_hook=manager_job.unique)
        if not (isinstance(value, dict) and set(value) == EVIDENCE_FIELDS and value["job"] == job
                and value["pass"] == pass_id and value["outcome"] in ("done", "held")
                and isinstance(value["words"], str) and 0 < len(value["words"].strip()) <= WORDS_MAX
                and not re.search(r"[\x00-\x1f\x7f]", value["words"])):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        raise Refused("evidence_invalid") from None
    return value["outcome"], manager_job.sha256(raw)


def local_outcome(company, job, pass_id, status):
    """(reason or None when the job is locally done, evidence digest)."""
    try:
        outcome, digest = evidence(company, job, pass_id)
    except Refused as refused:
        outcome, digest = str(refused), None
    if status == 76:
        return "refused_before_work", digest
    if status != 0:
        return f"agent_exit_{status}", digest
    if digest is None:
        return outcome, None
    return (None if outcome == "done" else "agent_held"), digest


def call(*args):
    """One Business call through the starter's own paired rer: (exit, parsed answer or None). Raises on no answer."""
    node, rer = os.environ.get("RER_STARTER_NODE"), os.environ.get("RER_STARTER_RER")
    if not node or not rer:
        raise OSError("no paired launcher")
    result = subprocess.run([node, rer, "business", "call", *args, "--json"], stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=CALL_SECONDS)
    try:
        answer = json.loads(result.stdout)
    except ValueError:
        answer = None
    return result.returncode, answer


def session_open(pass_id):
    """None when Stop is clear and this executor's session for the pass is open; else why nothing may be written."""
    try:
        code, handover = call("read_handover")
    except (OSError, subprocess.SubprocessError):
        return "stop_unconfirmed"
    if code != 0 or not isinstance(handover, dict) or not isinstance(handover.get("stopped"), bool):
        return "stop_unconfirmed"
    if handover["stopped"]:
        return "stopped"
    try:
        states = [row["state"] for row in handover["sessions"] if row["session"] == pass_id]
    except (KeyError, TypeError):
        return "stop_unconfirmed"
    return None if states in (["started"], ["working"]) else "session_not_open"


def report(pass_id, state):
    """The one silent close and how the Business answered it. Never repeated, whatever the answer."""
    sent = {"sent": True, "state": state}
    try:
        code, answer = call("session.report", "--session", pass_id, "--state", state, "--words", WORDS[state])
    except (OSError, subprocess.SubprocessError):
        return {**sent, "result": "unconfirmed"}, "ack_lost"
    if code == 0 and isinstance(answer, dict) and "status" not in answer and "code" not in answer:
        reported_at = answer.get("reported_at")
        if answer.get("session") == pass_id and answer.get("state") == state and instant(reported_at):
            return {**sent, "result": "accepted", "reported_at": reported_at}, None
        return {**sent, "result": "unconfirmed"}, "ack_mismatch"
    if code != 0 and isinstance(answer, dict):
        refusal = answer.get("code") if isinstance(answer.get("code"), str) else None
        status = answer.get("http_status") if isinstance(answer.get("http_status"), int) else None
        # A tool's refusal or a 4xx is the Business declining the write; anything else may or may not have landed.
        if refusal or (status is not None and 400 <= status < 500):
            remote = {**sent, "result": "refused", "code": refusal and refusal[:60], "http_status": status}
            return remote, "business_paused" if refusal == "business_paused" or status == 409 else "report_refused"
    return {**sent, "result": "unconfirmed"}, "ack_lost"


def usage(company, job, digest=None):
    """The attempt's usage finding as kept in the terminal. read: verified (the bytes match the pool's printed digest),
    unverified (no digest was handed over), mismatch (the file is not what the pool wrote), absent or unreadable."""
    record = manager_job.usage_path(job)
    path = company / record
    kept = {"record": record, "read": "absent", "sha256": None, "finding": None}
    if not path.exists() and not path.is_symlink():
        return kept
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > USAGE_MAX:
            raise ValueError
        raw = path.read_bytes()
        finding = json.loads(raw, object_pairs_hook=manager_job.unique)
        if not isinstance(finding, dict) or finding.get("schema") != "rer.attempt-usage/1":
            raise ValueError
    except (OSError, ValueError):
        return {**kept, "read": "unreadable"}
    sha = manager_job.sha256(raw)
    read = "unverified" if not digest else "verified" if digest == sha else "mismatch"
    return {**kept, "read": read, "sha256": sha, "finding": finding}


def remote_from_receipts(folder):
    """What the Business may hold when the closing runner did not record its answer: a claim may have been sent."""
    claim = manager_job.read_json(folder / "closing.json")
    if claim is None:
        return {"sent": False, "result": "not_sent"}
    return {"sent": "unknown", "state": claim["state"], "result": "unconfirmed"}


def terminal(job, pass_id, reason, remote, local=None, used=None):
    return {
        "job": job, "pass_id": pass_id, "outcome": "closed" if reason is None else "held", "reason": reason,
        "local": local, "remote": remote, "usage": used, "at": manager_job.now_utc(),
    }


def supervised(dispatched):
    """The runner's starter is still the one that started it: Stop can still reach this runner."""
    starter = dispatched.get("starter") or {}
    parent = manager_job.process_identity(os.getppid())
    current = parent and manager_job.process_identity(parent[0])
    return bool(parent and parent[0] == starter.get("pid") and current and current[1] == starter.get("start"))


def close(company, job, dispatched, pass_id, status, usage_sha256=None):
    """The runner's one close. Returns the terminal (an earlier one unchanged)."""
    folder = manager_job.job_dir(company, job)
    existing = manager_job.read_json(folder / "terminal.json")
    if existing is not None:
        return existing
    reason, digest = local_outcome(company, job, pass_id, status)
    local = {"reason": reason, "exit": status, "evidence_sha256": digest}
    if not supervised(dispatched):
        remote, final = {"sent": False, "result": "not_sent"}, "orphaned"
    elif reason == "refused_before_work":
        remote, final = {"sent": False, "result": "not_sent"}, reason
    elif (closed_by := session_open(pass_id)) is not None:
        remote, final = {"sent": False, "result": "not_sent"}, closed_by
    else:
        state = "finished" if reason is None else "stopped"
        try:
            manager_job.create_once(folder / "closing.json", {
                "job": job, "pass_id": pass_id, "session": pass_id, "state": state, "words": WORDS[state],
                "local_reason": reason, "evidence_sha256": digest, "at": manager_job.now_utc()})
        except FileExistsError:
            remote, final = remote_from_receipts(folder), "claim_spent"
        else:
            remote, failed = report(pass_id, state)
            final = reason or failed
    try:
        manager_job.create_once(folder / "terminal.json", terminal(job, pass_id, final, remote, local, usage(company, job, usage_sha256)))
    except FileExistsError:
        pass
    return manager_job.read_json(folder / "terminal.json")
