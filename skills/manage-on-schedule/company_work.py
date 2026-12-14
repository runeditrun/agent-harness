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


def refusal(item, old, prior):
    # The exact step is permanent. A hold covers the whole work until its latest attempt is reconciled.
    if old and old["state"] in ("advanced", "done"):
        return f"Already {old['state']}. Verify the recorded step."
    if old and old["state"] == "interrupted":
        return "Never repeat an interrupted step. Reconcile its effect read-only."
    if old and old is not prior:
        return "Superseded attempt. Reconcile the latest step before planning more work."
    if "resume" in item and (not prior or not prior.get("attempt") or item["resume"] != prior["attempt"]):
        return "Stale resume. Check the latest attempt."
    if not prior or prior["state"] in ("advanced", "done"):
        return
    status = prior["state"]
    if status == "deferred":
        if not old:
            return "Resume the deferred step after quota returns."
    elif status in ("owner", "blocked", "interrupted"):
        # Only the manager can reconcile effects and correct the handoff. Its explicit
        # resume binds that decision to this attempt even on unchanged Business input.
        if "resume" not in item:
            return f"Work is {status}. Reconcile first and name the latest attempt in resume."
    else:
        return "Unresolved attempt. Check its status before continuing."


def assignments(plan, scope, history):
    batch, skipped = {}, []
    taken = set()
    latest = {key.rsplit("/", 1)[0]: value for key, value in history.items()}
    for index, item in enumerate(plan):
        if not isinstance(item, dict) or set(item) - {"resume"} != {"tool", "work", "step"}:
            raise ValueError(index)
        tool, work, step = item["tool"], item["work"], item["step"]
        if tool not in scope["tools"] or not all(isinstance(v, str) and ID.fullmatch(v) for v in (work, step)):
            raise ValueError(index)
        key = f"{tool}/{work}/{step}"
        reason = refusal(item, history.get(key), latest.get(f"{tool}/{work}"))
        if key in batch:
            reason = "Duplicate in this plan. Check the single result."
        elif not reason and tool in taken:
            reason = "One writer per tool. Recheck and plan this step after the current result."
        if reason:
            skipped.append({"key": key, "reason": reason})
        else:
            taken.add(tool)
            batch[key] = item
    return batch, skipped


def read_plan(plan):
    items = json.loads(plan.read_text())
    if not isinstance(items, list):
        raise ValueError
    return items


def stranded():
    # The last handoff supersedes older ones, including an explicit []. It is a lead
    # for a fresh manager review only. Never run an assignment from an archived file.
    # Manager passes hold one lock. Within the last second use write order, not
    # the random UUID. Do not guess which handoff won if timestamps were lost.
    plans = {}
    for path in PASSES.iterdir():
        match = re.fullmatch(r"manager-(\d{8}T\d{6}Z)-[0-9a-f]{32}\.plan\.json", path.name)
        if match:
            plans.setdefault(match[1], []).append(path)
    if not plans:
        return
    times = {p: p.lstat().st_mtime_ns for p in plans[max(plans)]}
    newest = max(times.values())
    latest = [p for p, written in times.items() if written == newest]
    if len(latest) != 1:
        return
    plan = latest[0]
    if plan.is_symlink() or not plan.is_file():
        return
    scope = json.loads(os.environ["RER_COMPANY_WORK"])
    history = json.loads(STATE.read_text())["steps"]
    try:
        items = read_plan(plan)
        if {"managed_domain": "check"} in items:
            items.remove({"managed_domain": "check"})
        batch, _ = assignments(items, scope, history)
    except (ValueError, RecursionError):
        return
    if batch:
        print(plan.name)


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
    if not active(record, session):
        sys.exit(1)
    # Legacy rounds included productive batches. Start fresh even if an old limit was reached.
    fresh = scope["daily"] or state.get("cycle") != scope["business"]
    reset = "rounds" in state or (fresh and "stalled" in state)
    if reset:
        state.pop("rounds", None)
        state.pop("stalled", None)
        state.pop("pause", None)
    try:
        items = read_plan(plan)
        domain = {"managed_domain": "check"}
        requested = domain in items
        if requested:
            items.remove(domain)
        batch, skipped = assignments(items, scope, history)
    except (ValueError, RecursionError) as error:
        # Give the manager one opportunity to repair an invalid handoff, never poll a model for it.
        if state.get("invalid") != scope["change"]:
            state.update(invalid=scope["change"], revision=uuid.uuid4().hex)
        refusal = {"reason": "Invalid plan. No steps ran. Supply a JSON array with valid tool, work and step IDs."}
        if error.args and isinstance(error.args[0], int):
            refusal["assignment_index"] = error.args[0]
        state.update(plan=plan.name, skipped=[refusal])
        save(state)
        return
    if "domain" in scope:
        sys.path.insert(0, str(HERE))
        from managed_domain import reconcile
        reconcile(scope["domain"], session, Path(record), requested)
        if batch and not active(record, session):
            sys.exit(1)
    if requested and "domain" not in scope:
        skipped.append({"key": "managed_domain", "reason": "Wait for the managed domain owner answer."})
    if not batch and not skipped and not state.get("skipped") and not reset:
        return
    if state.get("pause"):
        skipped.extend({"key": key, "reason": "Assignments paused. See pause."} for key in batch)
        batch.clear()
    state.update(plan=plan.name, skipped=skipped)
    if not batch:
        save(state)
        return
    state.pop("invalid", None)
    state.update(revision=uuid.uuid4().hex, cycle=scope["business"])
    for key in batch:
        history.pop(key, None)  # retain latest attempt order for each tool and work
        history[key] = {"attempt": "helper-" + uuid.uuid4().hex, "change": scope["change"],
                        "business": scope["business"], "state": "interrupted"}
    # An abrupt exit leaves a reconciliation request, never an instruction to repeat an effect.
    save(state)
    with ThreadPoolExecutor(max_workers=len(batch)) as pool:
        running = {pool.submit(specialist, record, item, history[key]["attempt"]): key for key, item in batch.items()}
        progressed = False
        for result in as_completed(running):
            key = running.pop(result)
            try:
                outcome = result.result()
            except (OSError, ValueError, TypeError):
                outcome = "interrupted"
            history[key]["state"] = outcome
            # Save progress with its result even if another helper is interrupted.
            # Only the last return can establish a whole batch without progress.
            if outcome in ("done", "advanced"):
                progressed = True
                state["stalled"] = 0
            elif not running and not progressed:
                state["stalled"] = state.get("stalled", 0) + 1
                if state["stalled"] >= 8:
                    state["pause"] = "No step was completed or advanced in eight consecutive batches."
            save(state)


if __name__ == "__main__":
    if sys.argv[1:] == ["--stranded"]:
        stranded()
    else:
        dispatch(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
