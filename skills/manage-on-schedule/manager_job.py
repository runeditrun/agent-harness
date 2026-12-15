"""A named manager job that runs once, alone, in its own pass on one saved connection.

The operator files it once with `manager-job.py file`, choosing one Claude connection the starter settings already save
(their generated `agent` list, which nothing inside the seal writes) by its exact home and full model ID, as
passes/jobs/<id>/filing.json: {"job", "agent": {"kind": "claude", "home", "model"}, "listing", "text", "at"}. That
choice is stored once, there and nowhere else; nothing is added to the settings. It is never in the record's shared
manager-jobs.md, so no ordinary pass takes it up. The filing grants nothing: each read (status, dispatch, connection,
and the pool's own `--only` check) takes the settings as they are now, and the job runs only while their `agent` list
saves the filed home exactly once, as Claude, with the filed model. A settings file regenerated with that same
connection keeps it armed; one that removes, repeats or changes it, or settings that cannot be read, leave it `unbound`:
it waits, starts nothing and holds nothing back, and it runs once the same connection is saved again. A filing is never
replaced or rebound; another connection is another job. Its pass is an ordinary manager pass with the ordinary guard,
Business session and Stop.

Its receipts are passes/jobs/<id>/ (the guard keeps every pass out): filing.json, dispatched.json (its only start),
closing.json (its one claimed close) and terminal.json (its only outcome, manager_job_close.py). The pool's attempt log
and its usage finding (attempt-claude.log, attempt-claude.usage.json) are made there too, and lock-<runner>.json names
the pass and specialist locks each runner took together (take_lock) until they are gone, so the job runs beside no other
pass, and what a lost runner left is released by proof, never by age (manager-job.py release). A runner lost or stopped
after taking both and before dispatched.json leaves its record, and the job is held once, never started later. The
starter adds reconciled.json or hold.json for the job's effect on its saved cursors, and hold-ended.json once that hold
no longer matches (starter/jobs.mjs). Each is created once and never replaced, so a job is never started twice, and a
Stop, crash, refusal or unclear end is held, never retried or reported again.

A company with no filing and no receipts never reaches past `known()`.
"""

import ctypes
from datetime import datetime, timezone
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile


STATE = Path("passes/jobs")
WAIT = 79  # nothing was started; the job stays armed
REFUSED = 3
JOB = re.compile(r"[a-z0-9][a-z0-9-]{2,63}")
LISTING = re.compile(r"[a-z0-9][a-z0-9_-]{0,40}")
MODEL = re.compile(r"claude-[a-z]+(?:-[0-9]+)+")  # agent_pool.py ONLY_MODEL: an alias can name another model later
PASS_ID = re.compile(r"manager-(\d{8}T\d{6}Z)")
ENTRY_MAX = 16384


class Refused(ValueError):
    """The job cannot start or close. The reason is a short code, never file contents."""


def now_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    """A JSON object whose every key appears once: a repeated key is two answers, never its last."""
    if len({key for key, _ in pairs}) != len(pairs):
        raise ValueError("repeated key")
    return dict(pairs)


def settings_path():
    return os.environ.get("RER_STARTER_SETTINGS", "")


def saved(settings):
    """The starter settings' saved connections (`agent`), as the pool reads them. Refused settings_invalid if they cannot
    be read, are a desktop's, or save any connection without a kind, an absolute home and a model."""
    try:
        config = json.loads(Path(settings).read_bytes(), object_pairs_hook=unique) if settings else None
    except (OSError, ValueError):
        raise Refused("settings_invalid")
    agents = config.get("agent") if isinstance(config, dict) else None
    if not isinstance(agents, list) or not agents or config.get("desktop") is True:
        raise Refused("settings_invalid")
    for entry in agents:
        if not (isinstance(entry, dict) and entry.get("kind") in ("claude", "codex")
                and isinstance(entry.get("home"), str) and os.path.isabs(entry["home"])
                and isinstance(entry.get("model"), str) and entry["model"].strip()):
            raise Refused("settings_invalid")
    return agents


def eligible(settings, agent):
    """Nothing if the settings save agent's home exactly once, as Claude, with agent's model (the pool's rule,
    named_connection); else Refused with why: connection_absent, connection_duplicate or connection_changed."""
    at_home = [entry for entry in saved(settings) if entry["home"] == agent["home"]]
    if not at_home:
        raise Refused("connection_absent")
    if len(at_home) > 1:
        raise Refused("connection_duplicate")
    if at_home[0]["kind"] != "claude" or at_home[0]["model"] != agent["model"]:
        raise Refused("connection_changed")


def choices(settings):
    """[{"home", "model"}]: every connection a job can be filed on, in the settings' order."""
    agents = saved(settings)
    homes = [entry["home"] for entry in agents]
    return [{"home": entry["home"], "model": entry["model"]} for entry in agents
            if entry["kind"] == "claude" and MODEL.fullmatch(entry["model"]) and homes.count(entry["home"]) == 1]


def chosen(home, model):
    """The connection an operator names, by absolute home and full model ID (an alias can name another model later)."""
    if not (isinstance(home, str) and os.path.isabs(home) and isinstance(model, str) and MODEL.fullmatch(model)):
        raise Refused("connection_invalid")
    return {"kind": "claude", "home": home, "model": model}


def record_of(company):
    return company / "record" if (company / "record").is_dir() or not (company / "operations").is_dir() else company / "operations"


def job_dir(company, job):
    return company / STATE / job


def read_json(path):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return None


def filing(company, job):
    """The job's filing, {"job", "agent", "listing", "text", "at"}, or None if it was never filed. Refused if it is not
    one well-formed filing for this id."""
    try:
        raw = (job_dir(company, job) / "filing.json").read_bytes()
    except FileNotFoundError:
        return None
    except OSError:
        raise Refused("filing_invalid")
    try:
        filed = json.loads(raw, object_pairs_hook=unique)
    except ValueError:
        raise Refused("filing_invalid")
    if not (isinstance(filed, dict) and set(filed) == {"job", "agent", "listing", "text", "at"} and filed["job"] == job
            and isinstance(filed["text"], str) and filed["text"].strip() and len(filed["text"].encode()) <= ENTRY_MAX
            and (filed["listing"] is None or isinstance(filed["listing"], str) and LISTING.fullmatch(filed["listing"]))
            and isinstance(filed["agent"], dict) and filed["agent"].get("kind") == "claude"
            and set(filed["agent"]) == {"kind", "home", "model"}):
        raise Refused("filing_invalid")
    try:
        chosen(filed["agent"]["home"], filed["agent"]["model"])
    except Refused:
        raise Refused("filing_invalid")
    return filed


def bound(company, job, settings):
    """The filing, when the settings save its connection now exactly as filed; Refused with why it cannot run."""
    filed = filing(company, job)
    if filed is None:
        raise Refused("not_filed")
    eligible(settings, filed["agent"])
    return filed


def create_once(path, value):
    """Write a receipt that exists whole or not at all, and never replaces one already there (FileExistsError)."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    data = (json.dumps(value, indent=1, sort_keys=True) + "\n").encode()
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".staged-", delete=False) as staged:
        try:
            staged.write(data)
            staged.flush()
            os.fsync(staged.fileno())
            os.link(staged.name, path)
        finally:
            os.unlink(staged.name)
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def received(company):
    """Every job with a filing or receipts."""
    root = company / STATE
    return sorted(p.name for p in root.iterdir() if p.is_dir() and JOB.fullmatch(p.name)) if root.is_dir() else []


def state(company, job, settings):
    """(state, the filing as bound now when armed, else None)."""
    folder = job_dir(company, job)
    if (folder / "terminal.json").exists():
        return "terminal", None
    if (folder / "dispatched.json").exists():
        return "dispatched", None
    try:
        filed = bound(company, job, settings)
    except Refused as why:
        # Filed but its connection is not saved now as filed (removed, repeated, changed, unreadable settings or
        # filing): it waits.
        return ("unfiled" if str(why) == "not_filed" else "unbound"), None
    return "armed", filed


def known(company, settings):
    """(settings unreadable, [(id, state, bound filing or None)]) for every job with a filing or receipts."""
    jobs = received(company)
    if not jobs:
        return False, []
    try:
        saved(settings)
        invalid = False
    except Refused:
        invalid = True
    return invalid, [(job, *state(company, job, settings)) for job in jobs]


class _BsdInfo(ctypes.Structure):
    _fields_ = [("flags", ctypes.c_uint32), ("status", ctypes.c_uint32), ("xstatus", ctypes.c_uint32),
                ("pid", ctypes.c_uint32), ("ppid", ctypes.c_uint32), ("ids", ctypes.c_uint32 * 6), ("rfu", ctypes.c_uint32),
                ("comm", ctypes.c_char * 16), ("name", ctypes.c_char * 32), ("nfiles", ctypes.c_uint32),
                ("pgid", ctypes.c_uint32), ("pjobc", ctypes.c_uint32), ("tdev", ctypes.c_uint32), ("tpgid", ctypes.c_uint32),
                ("nice", ctypes.c_int32), ("start_sec", ctypes.c_uint64), ("start_usec", ctypes.c_uint64)]


def process_identity(pid):
    """(parent pid, start time) of a live process, or None. The start time tells a reused pid apart.

    Read from the kernel, not ps: the seal refuses ps (set-user-ID) and answers only for its own processes.
    """
    pid = int(pid)
    if sys.platform == "darwin":
        info = _BsdInfo()
        size = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True).proc_pidinfo(
            ctypes.c_int(pid), ctypes.c_int(3), ctypes.c_uint64(0), ctypes.byref(info), ctypes.c_int(ctypes.sizeof(info)))
        if size != ctypes.sizeof(info) or info.pid != pid:
            return None
        return int(info.ppid), f"{info.start_sec}.{info.start_usec:06d}"
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()
    except OSError:
        return None
    return int(fields[1]), fields[19]


def alive(process):
    identity = process_identity(process["pid"])
    return identity is not None and identity[1] == process["start"]


LOCK = Path("passes/.lock")
SPECIALIST_LOCK = Path("passes/.specialist-lock")
RENAME_EXCL = {"darwin": 0x4}  # renamex_np(2): fail with EEXIST rather than replace an empty directory already there


def lock_identity(path):
    """[device, inode, birth time] of the folder at path, or None. A folder made again never has the same identity, and
    a move keeps it. Where the system keeps no birth time an inode can be reused, so there is no identity (None)."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return None
    if not stat.S_ISDIR(info.st_mode) or not hasattr(info, "st_birthtime"):
        return None
    return [info.st_dev, info.st_ino, repr(info.st_birthtime)]


def lock_records(company, job):
    return sorted(job_dir(company, job).glob("lock-*.json"))


def staged_locks(record_path):
    """The two folders a runner made beside its lock record, (pass lock, specialist lock), before moving them."""
    name = record_path.name[len("lock-"):-len(".json")]
    return record_path.parent / f".lock-{name}", record_path.parent / f".speclock-{name}"


def _move_excl(source, target):
    """Move a folder to target unless anything is there. 0 moved, else the errno."""
    libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib" if sys.platform == "darwin" else None, use_errno=True)
    if sys.platform in RENAME_EXCL:
        moved = libc.renamex_np(bytes(source), bytes(target), ctypes.c_uint(RENAME_EXCL[sys.platform]))
    else:  # Linux: renameat2(AT_FDCWD, ..., RENAME_NOREPLACE)
        moved = libc.renameat2(-100, bytes(source), -100, bytes(target), ctypes.c_uint(1))
    return 0 if moved == 0 else ctypes.get_errno()


def take_lock(company, job, runner_pid):
    """The pass lock and the specialist lock for a job's runner, so the job runs beside nothing: the same empty
    passes/.lock and passes/.specialist-lock every other taker makes and its holder removes, made so that neither is ever
    unattributed. Both folders are made in the job's receipts, their identities and the runner recorded (fsync), and
    only then moved into place, each failing if any lock is there. True if both are taken; False if another holds either
    (nothing of this runner is left). The job is taken only once both are moved: a staged folder left in the receipts
    shows a runner lost before it held both."""
    runner = process_identity(runner_pid)
    if runner is None or os.getppid() != runner_pid:
        raise Refused("runner_unknown")
    folder = job_dir(company, job)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    record = folder / f"lock-{runner_pid}-{runner[1]}.json"
    staged = staged_locks(record)
    targets = (company / LOCK, company / SPECIALIST_LOCK)
    moved = []
    try:
        for path in staged:
            os.mkdir(path, 0o700)
        create_once(record, {"runner": {"pid": runner_pid, "start": runner[1], "leader": os.getpgid(runner_pid) == runner_pid},
                             "identity": lock_identity(staged[0]), "specialist": lock_identity(staged[1]), "at": now_utc()})
        for path, target in zip(staged, targets):
            error = _move_excl(path, target)
            if error == errno.EEXIST:
                # Another holds it: this runner's own moved lock goes back first, then its record, then what is staged.
                for taken in reversed(moved):
                    os.rmdir(taken)
                moved = []
                record.unlink()
                return False
            if error:
                raise OSError(error, "rename")
            moved.append(target)
    finally:
        for path in staged:
            if path.is_dir() and not moved:
                os.rmdir(path)
    return True


def attempt_prefix(job):
    """The pool's prefix for the job's one attempt, inside its guarded receipts: <prefix>-claude.log is the CLI's output
    and <prefix>-claude.usage.json the pool's redacted usage finding, written once from the CLI's own output pipe."""
    if not JOB.fullmatch(job or ""):
        raise Refused("job_invalid")
    return f"{STATE}/{job}/attempt"


def usage_path(job):
    return attempt_prefix(job) + "-claude.usage.json"
