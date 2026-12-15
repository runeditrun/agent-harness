#!/usr/bin/env python3
"""A named manager job's lifecycle (manager_job.py says what it is). Nothing here mails, retries or resumes.

Operator:
    manager-job.py choices                          the saved Claude connections a job can be filed on, [{"home",
                                                    "model"}], from the settings as generated
    manager-job.py file COMPANY JOB HOME MODEL [LISTING]   file the job once with its text (stdin) on that saved
                                                    connection exactly, as passes/jobs/JOB/filing.json; refused unless the
                                                    settings save it now, or if the job is filed
Starter:
    manager-job.py status COMPANY                   {"invalid": bool, "jobs": [{"id", "state", "listing", "stranded",
                                                    "limited_until"}]} invalid: the settings cannot be read; state:
                                                    unfiled, armed, unbound (filed, but the settings do not save its
                                                    connection exactly once as filed: it waits and holds nothing back),
                                                    dispatched or terminal; stranded: a lost runner of the job left a
                                                    lock or its claim; limited_until: an armed job's connection, as bound
                                                    now, is at its limit until then (epoch seconds), else 0
    manager-job.py end COMPANY JOB stopped|interrupted   the outcome of a job pass the starter ended
    manager-job.py reconcile COMPANY [stopped]      hold a started job whose runner is gone (ambiguous, ending what its
                                                    group left running) or orphaned, ending the orphan; after Stop, end
                                                    any live runner, held as stopped; then release what lost runners
                                                    left of the locks, holding a claim they took but never started
                                                    (release)
Runner (run-pass.sh):
    manager-job.py lock COMPANY JOB RUNNER_PID      take the pass and specialist locks for the job's runner (exit 75
                                                    while either is held)
    manager-job.py dispatch COMPANY PASS_ID JOB RUNNER_PID   under both locks: start the job once, print its prompt; held
                                                    (exit 1) if the Business says Stop; refused unless bound as filed
    manager-job.py connection COMPANY JOB           its filed and still saved connection's home and model and the
                                                    pool's attempt prefix, NUL-separated
    manager-job.py close COMPANY PASS_ID JOB STATUS [USAGE_SHA256]   the one close and outcome (manager_job_close.py),
                                                    with the digest agent_pool.py --only printed for its usage finding
    manager-job.py notice COMPANY                   what an ordinary manager pass is told about named jobs (may be empty)

Exit 0 done (close: closed), 1 held, 75 the pass lock is held, 79 not started and still armed, 3 refused.
"""

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

sys.dont_write_bytecode = True  # the harness is read-only data: a compiled file in it reads as a change
sys.path.insert(0, str(Path(__file__).resolve().parent))
import manager_job
from manager_job import REFUSED, WAIT, Refused
import manager_job_close

BUSY = 75  # run-pass.sh's exit while another holds the pass lock


def log(words):
    print(f"{manager_job.now_utc()} manager job: {words}", file=sys.stderr, flush=True)


def hold(company, job, reason, pass_id=None):
    """The job's only outcome when its runner did not record one. A second writer finds the first and changes nothing."""
    folder = manager_job.job_dir(company, job)
    try:
        manager_job.create_once(folder / "terminal.json", manager_job_close.terminal(
            job, pass_id, reason, manager_job_close.remote_from_receipts(folder), used=manager_job_close.usage(company, job)))
    except FileExistsError:
        return
    log(f"{job} held ({reason})")


def the_job(company, job):
    """The filing: it runs only while the settings save its connection exactly as filed, and is never rebound."""
    return manager_job.bound(company, job, manager_job.settings_path())


def file(company, job, home, model, listing, text):
    """The operator's one filing: the job's text on one connection the settings save now, chosen by its exact home and
    full model ID, created once and never replaced. It adds no connection and changes no settings."""
    agent = manager_job.chosen(home, model)
    if listing is not None and not manager_job.LISTING.fullmatch(listing):
        raise Refused("listing_invalid")
    if not text.strip() or len(text.encode()) > manager_job.ENTRY_MAX:
        raise Refused("text_invalid")
    manager_job.eligible(manager_job.settings_path(), agent)
    try:
        manager_job.create_once(manager_job.job_dir(company, job) / "filing.json",
                                {"job": job, "agent": agent, "listing": listing, "text": text, "at": manager_job.now_utc()})
    except FileExistsError:
        raise Refused("already_filed")
    log(f"{job} filed")


def limited(company, agent):
    """When the connection's limit resets (epoch seconds), or 0 if it is not at its limit."""
    try:
        limits = json.loads((company / "passes" / ".agent-limits.json").read_text())
    except FileNotFoundError:
        return 0
    until = limits.get(agent["kind"] + ":" + agent["home"], 0)
    return until if until > time.time() else 0


def handover():
    """The Business's current handover when it says whether Stop is on, else None (the job stays armed)."""
    try:
        code, answer = manager_job_close.call("read_handover")
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if code != 0 or not isinstance(answer, dict) or not isinstance(answer.get("stopped"), bool):
        return None
    return answer


def prompt(company, record, pass_id, job, entry):
    evidence = manager_job_close.evidence_path(company, pass_id)
    return "\n".join([
        f"Run one manager pass for {company}. Read pack/AGENTS.md, pack/roles/company-manager.md and",
        f"pack/skills/manage-on-schedule/SKILL.md. The company record is {record}. Use pass id {pass_id}.",
        f"This pass works only manager job {job}, filed for this pass alone as below. Leave manager-jobs.md, owner",
        "requests, releases and the company's other work to the next pass. This job is started once: it is never retried.",
        "Record its outcome in manager-daily.md as the scheduled skill says. Last, write exactly this JSON file, "
        f"{evidence}, with no other keys: "
        + json.dumps({"job": job, "pass": pass_id, "outcome": "done or held", "words": "one plain sentence"})
        + ". The runner ends the Business session once.",
        "The filed job:", entry,
    ])


def dispatch(company, pass_id, job, runner_pid):
    filed = the_job(company, job)
    if not manager_job.PASS_ID.fullmatch(pass_id):
        raise Refused("pass_id_invalid")
    folder = manager_job.job_dir(company, job)
    if (folder / "dispatched.json").exists() or (folder / "terminal.json").exists():
        raise Refused("already_started")
    record = manager_job.record_of(company)
    entry = filed["text"]
    if limited(company, filed["agent"]):
        log(f"{job} waits for its connection's limit to reset")
        return None
    answer = handover()
    if answer is None:
        log(f"{job} waits for the Business to answer with Stop clear")
        return None
    if answer["stopped"]:
        # Taken under Stop: held once, silently, and never picked up after Stop clears.
        hold(company, job, "stopped")
        return False
    runner = manager_job.process_identity(runner_pid)
    starter = runner and manager_job.process_identity(runner[0])
    if runner is None or starter is None or os.getppid() != runner_pid:
        raise Refused("runner_unknown")
    wanted = answer.get("wanted")
    # The starter compares the Business's choices after the job with these (starter/jobs.mjs).
    manager_job.create_once(folder / "dispatched.json", {
        "job": job, "pass_id": pass_id, "at": manager_job.now_utc(), "listing": filed["listing"],
        "runner": {"pid": int(runner_pid), "start": runner[1]}, "starter": {"pid": runner[0], "start": starter[1]},
        "agent": {"kind": filed["agent"]["kind"], "model": filed["agent"]["model"],
                  "home_sha256": manager_job.sha256(filed["agent"]["home"].encode())},
        "filing_sha256": manager_job.sha256(entry.encode()),
        "wanted_before": wanted if isinstance(wanted, list) else None,
    })
    log(f"{job} started as {pass_id}")
    return prompt(company, record, pass_id, job, entry)


def close(company, pass_id, job, status, digest=None):
    folder = manager_job.job_dir(company, job)
    dispatched = manager_job.read_json(folder / "dispatched.json")
    if not dispatched or dispatched["pass_id"] != pass_id:
        raise Refused("not_started")
    # Only the runner that started the job closes it, never a process the agent started.
    runner = manager_job.process_identity(os.getppid())
    if os.getppid() != dispatched["runner"]["pid"] or runner is None or runner[1] != dispatched["runner"]["start"]:
        raise Refused("not_the_runner")
    terminal = manager_job_close.close(company, job, dispatched, pass_id, status, digest)
    used = terminal.get("usage") or {}
    log(f"{job} {terminal['outcome']}" + (f" ({terminal['reason']})" if terminal["reason"] else "")
        + f", remote {terminal['remote']['result']}, usage {used.get('read')} {(used.get('finding') or {}).get('finding')}")
    return terminal["outcome"]


def started_open(company, job):
    folder = manager_job.job_dir(company, job)
    dispatched = manager_job.read_json(folder / "dispatched.json")
    return None if not dispatched or (folder / "terminal.json").exists() else dispatched


def end(company, job, reason):
    # The starter ends a pass it has already stopped; while its runner lives, the runner itself records the outcome.
    dispatched = started_open(company, job)
    if dispatched and not manager_job.alive(dispatched["runner"]):
        hold(company, job, reason, dispatched["pass_id"])
    release(company, job, reason)


def quiesce(runner, grace=15):
    """End a started runner's whole process group (the starter starts it as a group leader). False if it cannot."""
    pid = runner["pid"]
    try:
        if os.getpgid(pid) != pid or not manager_job.alive(runner):
            return not manager_job.alive(runner)
    except ProcessLookupError:
        return True
    return end_group(pid, grace)


def left_running(runner):
    """A lost runner's own process group still holding its pool or agent. The kernel never hands out a pid that is still
    a group's id, so a group by the runner's pid with no live process of that pid is the runner's own."""
    if manager_job.process_identity(runner["pid"]) is not None:
        return False
    try:
        os.killpg(runner["pid"], 0)
    except (ProcessLookupError, PermissionError):
        return False
    return True


def end_group(pid, grace=15):
    try:
        os.killpg(pid, signal.SIGTERM)
        for sig, wait in ((None, grace), (signal.SIGKILL, 5)):
            if sig:
                os.killpg(pid, sig)
            deadline = time.monotonic() + wait
            while time.monotonic() < deadline:
                os.killpg(pid, 0)
                time.sleep(0.1)
    except ProcessLookupError:
        return True
    return False


def reconcile(company, stopping=False):
    """Started jobs this starter does not run: gone is ambiguous; orphaned (its starter gone) or, after Stop, any live
    runner is ended first. A runner still supervised by its own live starter keeps its window."""
    for job in manager_job.received(company):
        dispatched = started_open(company, job)
        if not dispatched:
            continue
        runner, starter = dispatched["runner"], dispatched.get("starter") or {}
        reason = "stopped" if stopping else "ambiguous"
        if manager_job.alive(runner):
            parent = manager_job.process_identity(runner["pid"])
            supervisor = parent and manager_job.process_identity(parent[0])
            if not stopping and parent and parent[0] == starter.get("pid") and supervisor and supervisor[1] == starter.get("start"):
                continue
            if not quiesce(runner):
                log(f"{job} could not end its runner; it keeps its window")
                continue
            reason = "stopped" if stopping else "orphaned"
        elif left_running(runner) and not end_group(runner["pid"]):
            log(f"{job} could not end what its lost runner left running")
            continue
        hold(company, job, reason, dispatched["pass_id"])
    for job in manager_job.received(company):
        release(company, job, "stopped" if stopping else "interrupted")


def lost_locks(company, job):
    """[(record path, record)] for this job's runners that are gone: a record's runner identity is no live process."""
    lost = []
    for path in manager_job.lock_records(company, job):
        try:
            record = manager_job.read_json(path)
            if not manager_job.alive(record["runner"]):
                lost.append((path, record))
        except (ValueError, KeyError, TypeError):
            log(f"{job} cannot read {path.name}; it proves nothing")
    return lost


def held_locks(company, record):
    """[lock path] of the locks whose folder is still the very one this record names (identity)."""
    pairs = ((manager_job.LOCK, record.get("identity")), (manager_job.SPECIALIST_LOCK, record.get("specialist")))
    return [company / lock for lock, identity in pairs
            if identity is not None and manager_job.lock_identity(company / lock) == identity]


def claimed(company, job, path):
    """A lost runner had taken the job (both locks moved: nothing of it is staged) and never started it."""
    folder = manager_job.job_dir(company, job)
    return (not any(staged.exists() for staged in manager_job.staged_locks(path))
            and not (folder / "dispatched.json").exists() and not (folder / "terminal.json").exists())


def release(company, job, reason="interrupted"):
    """Settle what this job's lost runners left, by proof only. A runner lost or stopped after taking the job and before
    dispatched.json has its one held outcome (reason), so the job is never started after a restart or unpause. A lock
    goes only when the folder there is the very one the runner recorded before it existed (identity), that runner is
    gone, and nothing of its own process group is left (it ended them or they are ended here; the runner was its
    group's leader). A lock of any other identity is another holder's and stays, whatever its age; so does one whose
    runner's group cannot be ended."""
    for path, record in lost_locks(company, job):
        runner = record["runner"]
        # Held first, whatever happens to its locks: a job it took is never started later.
        if claimed(company, job, path):
            hold(company, job, reason)
        held = held_locks(company, record)
        if held and not runner.get("leader"):
            log(f"{job} keeps its locks: its lost runner did not lead its own group")
            continue
        if held and left_running(runner) and not end_group(runner["pid"]):
            log(f"{job} keeps its locks: what its lost runner left running did not end")
            continue
        try:
            for lock in held:
                os.rmdir(lock)
                log(f"{job} released the {lock.name} its lost runner left")
        except OSError:
            log(f"{job} keeps a lock: something was put in it")
            continue
        # Its locks are gone (or never moved: lost before), and those identities never come back.
        try:
            for staged in manager_job.staged_locks(path):
                if staged.is_dir():
                    os.rmdir(staged)
            path.unlink()
        except OSError:
            log(f"{job} could not remove {path.name}")


def stranded(company, job):
    return any(held_locks(company, record) or claimed(company, job, path) for path, record in lost_locks(company, job))


def listing(company, job):
    """The tool a filed job may add, or None (also for a filing that cannot be read)."""
    try:
        return (manager_job.filing(company, job) or {}).get("listing")
    except Refused:
        return None


def status(company):
    invalid, jobs = manager_job.known(company, manager_job.settings_path())
    return {"invalid": invalid, "jobs": [{"id": job, "state": state, "listing": listing(company, job),
                                          "stranded": stranded(company, job),
                                          "limited_until": limited(company, filed["agent"]) if filed else 0}
                                         for job, state, filed in jobs]}


def notice(company):
    lines = []
    for job, state, _ in manager_job.known(company, manager_job.settings_path())[1]:
        if state == "terminal":
            outcome = manager_job.read_json(manager_job.job_dir(company, job) / "terminal.json")["outcome"]
            lines.append(f"Manager job {job} ran once in its own pass and is {outcome}. Never take it up or repeat it.")
        elif state != "unfiled":
            tool = listing(company, job)  # checked as a listing when the filing is read
            sets_up = f", with the {tool} tool it sets up," if tool else ""
            lines.append(f"Manager job {job} runs only in its own pass. Leave it{sets_up} to that pass.")
    return "\n".join(lines)


def main(argv):
    if not argv:
        sys.exit(__doc__)
    os.umask(0o077)
    command, *args = argv
    try:
        if command == "choices" and not args:
            print(json.dumps(manager_job.choices(manager_job.settings_path())))
            return 0
        company = Path(args[0]).resolve()
        if command == "file" and len(args) in (4, 5):
            if not manager_job.JOB.fullmatch(args[1]):
                raise Refused("job_invalid")
            file(company, args[1], args[2], args[3], args[4] if len(args) == 5 else None,
                 sys.stdin.buffer.read().decode("utf-8"))
        elif command == "status" and len(args) == 1:
            print(json.dumps(status(company)))
        elif command == "lock" and len(args) == 3:
            if not manager_job.JOB.fullmatch(args[1]):
                raise Refused("job_invalid")
            if not manager_job.take_lock(company, args[1], int(args[2])):
                return BUSY
        elif command == "dispatch" and len(args) == 4:
            text = dispatch(company, args[1], args[2], int(args[3]))
            if text is None:
                return WAIT
            if text is False:
                return 1
            sys.stdout.write(text)
        elif command == "connection" and len(args) == 2:
            agent = the_job(company, args[1])["agent"]
            sys.stdout.write(agent["home"] + "\0" + agent["model"] + "\0" + str(company / manager_job.attempt_prefix(args[1])) + "\0")
        elif command == "close" and len(args) in (4, 5):
            digest = args[4] if len(args) == 5 and manager_job_close.DIGEST.fullmatch(args[4]) else None
            return 0 if close(company, args[1], args[2], int(args[3]), digest) == "closed" else 1
        elif command == "end" and len(args) == 3 and args[2] in ("stopped", "interrupted"):
            end(company, args[1], args[2])
        elif command == "reconcile" and args[1:] in ([], ["stopped"]):
            reconcile(company, stopping=args[1:] == ["stopped"])
        elif command == "notice" and len(args) == 1:
            text = notice(company)
            if text:
                sys.stdout.write(text)
        else:
            sys.exit(__doc__)
    except Refused as refused:
        log(f"refused ({refused})")
        return REFUSED
    except (OSError, ValueError, KeyError, TypeError) as error:
        log(f"refused ({type(error).__name__})")
        return REFUSED
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
