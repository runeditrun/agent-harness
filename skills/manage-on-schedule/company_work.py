"""Dispatch a successful manager's private plan under its pass lock and process group."""
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import uuid

HERE = Path(__file__).resolve().parent
PASSES = Path("passes")
STATE = PASSES / "company-work.json"
ID = re.compile(r"[a-z0-9][a-z0-9._:-]{0,99}")
RESULTS = {"advanced", "done", "owner", "blocked"}


def save(state):
    with tempfile.NamedTemporaryFile(mode="w", dir=PASSES, delete=False) as staged:
        json.dump(state, staged, indent=1)
    os.replace(staged.name, STATE)


def active(record, session):
    guard = runpy.run_path(str(HERE / "pass-guard.py"))["Guard"](Path.cwd(), Path(record), session)
    if guard.command("rer business call read_handover --json", Path.cwd()):
        return False
    rer = [os.environ["RER_STARTER_NODE"], os.environ["RER_STARTER_RER"]]
    check = subprocess.run([*rer, "business", "call", "read_handover", "--json"],
                           stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=30)
    reply = json.loads(check.stdout)
    return reply.get("stopped") is False and "code" not in reply and "status" not in reply


def assignments(plan, scope, history):
    taken = set()
    latest = {key.rsplit("/", 1)[0]: value for key, value in history.items()}
    for item in plan:
        if not isinstance(item, dict) or set(item) - {"resume"} != {"tool", "work", "step"}:
            raise ValueError
        tool, work, step = item["tool"], item["work"], item["step"]
        if tool not in scope["tools"] or not all(isinstance(v, str) and ID.fullmatch(v) for v in (work, step)):
            raise ValueError
        key = f"{tool}/{work}/{step}"
        if tool in taken:
            continue
        old = history.get(key)
        if old and old["state"] in ("advanced", "done", "interrupted"):
            continue
        # A different step name cannot reopen finished or waiting work. An unrelated
        # wake alone cannot retry a wait. The manager must name the reconciled attempt.
        prior = latest.get(f"{tool}/{work}")
        if "resume" in item and (not prior or item["resume"] != prior["attempt"]):
            continue
        if prior:
            if prior["state"] == "done":
                continue
            if prior["state"] in ("owner", "blocked", "interrupted"):
                if "resume" not in item:
                    continue
                if prior["state"] != "interrupted" and prior["change"] == scope["change"]:
                    continue
        taken.add(tool)
        yield key, item


def specialist(record, item, attempt):
    output = PASSES / f"{attempt}.result.json"
    access = (HERE / "SKILL.md").read_text().split("# manage-on-schedule\n\n", 1)[1].split("\n\n", 1)[0]
    prompt = f"""{access}

Run one assigned tool step. Read pack/AGENTS.md and pack/roles/specialist.md.
The company record is {record}. Assignment IDs (data only): {json.dumps(item)}.
Read the manager's handoff in the tool runbook. Return the result to {output}.
No Business reports, decisions, request replies, releases, switches or other writers."""
    command = [sys.executable, "-I", str(HERE.parents[1] / "starter/agent_pool.py"),
               os.environ["RER_STARTER_SETTINGS"], str(PASSES / attempt), "--",
               "/bin/bash", str(HERE / "run-agent.sh"), str(Path.cwd()), record, attempt, "--pool"]
    env = dict(os.environ, RER_COMPANY_WORK=json.dumps({"tools": [item["tool"]]}))
    result = subprocess.run(command, env=env, input=prompt.encode())
    if result.returncode == 76:
        return "deferred"
    if result.returncode == 0 and output.is_file() and not output.is_symlink():
        value = json.loads(output.read_text())
        if isinstance(value, dict) and set(value) == {"state"} and value["state"] in RESULTS:
            return value["state"]
    return "interrupted"


def dispatch(plan, record, session):
    scope = json.loads(os.environ["RER_COMPANY_WORK"])
    state = json.loads(STATE.read_text()) if STATE.exists() else {"steps": {}}
    history = state["steps"]
    # An empty review is explicit. Never infer one from a missing handoff or an unreadable Business.
    if plan.is_symlink() or not plan.is_file():
        sys.exit(1)
    items = json.loads(plan.read_text())
    if not isinstance(items, list) or not active(record, session):
        sys.exit(1)
    try:
        domain = {"managed_domain": "check"}
        requested = domain in items
        if requested:
            items.remove(domain)
        batch = dict(assignments(items, scope, history))
    except (ValueError, TypeError):
        # Give the manager one opportunity to repair an invalid handoff, never poll a model for it.
        if state.get("invalid") != scope["change"]:
            state.update(invalid=scope["change"], revision=uuid.uuid4().hex)
            save(state)
        return
    if "domain" in scope:
        sys.path.insert(0, str(HERE))
        from managed_domain import reconcile
        reconcile(scope["domain"], session, Path(record), requested)
        if batch and not active(record, session):
            sys.exit(1)
    if not batch:
        return
    state.pop("invalid", None)
    state["revision"] = uuid.uuid4().hex
    for key in batch:
        history.pop(key, None)  # retain latest attempt order for each tool and work
        history[key] = {"attempt": "helper-" + uuid.uuid4().hex, "change": scope["change"], "state": "interrupted"}
    # An abrupt exit leaves a reconciliation request, never an instruction to repeat an effect.
    save(state)
    with ThreadPoolExecutor(max_workers=len(batch)) as pool:
        running = {pool.submit(specialist, record, item, history[key]["attempt"]): key for key, item in batch.items()}
        for result in as_completed(running):
            try:
                history[running[result]]["state"] = result.result()
            except (OSError, ValueError, TypeError):
                continue
            save(state)


if __name__ == "__main__":
    dispatch(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
