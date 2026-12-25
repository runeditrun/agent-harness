"""What sessions read goes by itself, customers' messages included: a session's transcript in passes/, and with it the
folder of its own files, work/<pass id>/. passes/transcripts.json says after how many days without a new line (keep_days) and
from when that counts: since for transcripts, work_since for folders. The first session that finds no such file or no
work_since writes it, so nothing from before that session goes: a deletion cannot be undone. If any of it is odd, nothing goes."""
from datetime import datetime, timezone
import json
import os
import re
import shutil
import tempfile
import time

KEEP_DAYS = 30
TIME = "%Y-%m-%dT%H:%M:%SZ"
STAMP = "%Y%m%dT%H%M%SZ"
# The names agent_pool.py and run-pass.sh give one.
NAME = re.compile(r"(?:\d{8}T\d{6}Z|setup)-(?:.+-)?(?:claude|codex)\.log")
PASS_ID = r"(?:manager|specialist)-\d{8}T\d{6}Z"  # run-pass.sh


def moment(text, form=TIME):
    return datetime.strptime(text, form).replace(tzinfo=timezone.utc).timestamp()


def fail(error):
    raise error


def look(path):
    """When anything in it was first and last written, and whether a repository lies in it. A link counts as itself."""
    times, repository = [os.lstat(path).st_mtime], False
    if os.path.isdir(path) and not os.path.islink(path):
        for folder, folders, files in os.walk(path, onerror=fail):
            inside = folders + files
            times += [os.lstat(os.path.join(folder, name)).st_mtime for name in inside]
            repository = repository or ".git" in inside or {"HEAD", "objects", "refs"} <= set(inside)
    return min(times), max(times), repository


def named(company):
    """Every entry of work/ that the company's record names by its path. A pass id alone, as in a heading, names no folder."""
    found = set()
    for record in ("record", "operations"):
        for folder, folders, files in os.walk(company / record, onerror=fail) if (company / record).is_dir() else ():
            folders[:] = [name for name in folders if name != ".git"]
            for path in (os.path.join(folder, name) for name in folders + files):
                text = os.readlink(path) + "\n" if os.path.islink(path) else ""
                if os.path.isfile(path):
                    with open(path, errors="replace") as page:
                        text += page.read()
                found.update(name.rstrip(".:") for name in re.findall(r"work/([\w.:@+-]+)", text))
                found.update(name for pair in re.findall(rf"work/({PASS_ID})|({PASS_ID})/", text) for name in pair)
    return found


def clear(passes):
    now, path = time.time(), passes / "transcripts.json"
    today = time.strftime(TIME, time.gmtime(now))
    try:
        with path.open("x") as rule:
            json.dump({"keep_days": KEEP_DAYS, "since": today, "work_since": today}, rule)
        return
    except FileExistsError:
        pass
    except OSError:
        return
    try:
        rule = json.loads(path.read_text())
        days, since = rule["keep_days"], moment(rule["since"])
        work_since = moment(rule["work_since"]) if "work_since" in rule else None
        if type(days) is not int or not 1 <= days <= 3650:
            return
        # A session cut in the middle still has to go on from its own (agent_pool.py).
        unfinished = "".join(cut.read_text() for cut in passes.glob(".cut-*.json"))
        old = [entry.path for entry in os.scandir(passes) if NAME.fullmatch(entry.name) and entry.is_file(follow_symlinks=False)
               and since < entry.stat().st_mtime < now - days * 86400 and entry.name not in unfinished]
    except (OSError, ValueError, KeyError, TypeError):
        return
    for log in old:
        try:
            os.unlink(log)
        except OSError:
            pass
    try:
        if work_since is None:
            with tempfile.NamedTemporaryFile("w", dir=passes, prefix=".transcripts-", delete=False) as out:
                json.dump({**rule, "work_since": today}, out)
            os.replace(out.name, path)
        else:
            clear_work(passes, work_since, now - days * 86400, unfinished)
    except OSError:
        pass


def clear_work(passes, since, before, unfinished):
    """The folders of finished sessions whose transcript is gone. Any other entry of work/ stays, and so does a folder that is a
    link or is linked to, holds a repository or anything from before since, or that the record names."""
    company, work = passes.parent, passes.parent / "work"
    if work.is_symlink() or not work.is_dir():
        return
    entries = list(os.scandir(work))
    needed = " ".join([unfinished, *os.listdir(passes), *(os.readlink(entry.path) for entry in entries if entry.is_symlink())])
    # A session at work, however long it has slept, may use whatever was there when it began.
    locks = [passes / name for name in (".lock", ".specialist-lock")]
    before = min([before, *(os.lstat(lock).st_mtime for lock in locks if os.path.lexists(lock))])
    goes = []
    for entry in entries:
        stamp = entry.name.partition("-")[2]
        if not re.fullmatch(PASS_ID, entry.name) or not entry.is_dir(follow_symlinks=False) or stamp in needed:
            continue
        try:
            first, last, repository = look(entry.path)
            if since < moment(stamp, STAMP) and since < first and last < before and not repository:
                goes.append(entry)
        except (OSError, ValueError):
            pass
    # A record that is missing or empty names nothing, but may only have been moved away.
    if goes and any(page.is_file() for record in ("record", "operations") for page in (company / record).glob("*.md")):
        keep = named(company)
        for entry in goes:
            if entry.name not in keep:
                shutil.rmtree(entry.path, ignore_errors=True)
