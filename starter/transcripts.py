"""What sessions read goes by itself, customers' messages included: a session's transcript in passes/, and with it the
folder of its own files, work/<pass id>/. passes/transcripts.json says after how many days without a new line (keep_days) and
from when that counts: since for transcripts, work_since for folders. The first session that finds no such file or no
work_since writes it, so nothing from before that session goes: a deletion cannot be undone. If any of it is odd, nothing goes."""
from datetime import datetime, timezone
import errno
import json
import os
from pathlib import Path
import re
import shutil
import stat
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


def note_path(company, path, found):
    """Keep each work entry needed to open this path, including the ones holding intermediate links.
    Follow only these components, never a linked tree or a path outside the company."""
    work, here = company / "work", company
    parts = list(reversed(path.relative_to(company).parts))
    links = 0
    while parts:
        name = parts.pop()
        if name == "..":
            if here == company:
                return
            here = here.parent
            continue
        if here == work:
            found.add(name)
        entry = here / name
        try:
            mode = entry.lstat().st_mode
        except OSError as error:
            if error.errno in (errno.ENOENT, errno.ENOTDIR, errno.ENAMETOOLONG):
                return
            raise
        if not stat.S_ISLNK(mode):
            here = entry
            continue
        links += 1
        if links > 40:  # A cycle, or too many links to open.
            return
        target = Path(os.readlink(entry))
        if target.is_absolute():
            try:
                target = target.relative_to(company)
            except ValueError:
                return
            here = company
        parts.extend(reversed(target.parts))


def records(company):
    for name in ("record", "operations"):
        root = company / name
        if not root.is_symlink() and root.is_dir():
            yield root


def named(company):
    """Every entry of work/ that the company's record names by its path. A pass id alone, as in a heading, names no folder."""
    found = set()
    for record in records(company):
        for folder, folders, files in os.walk(record, onerror=fail):
            folders[:] = [name for name in folders if name != ".git"]
            for name in folders + files:
                path = Path(folder) / name
                if path.is_symlink():
                    # Keep the literal target as well as the work entries along it, without opening the linked file.
                    text = os.readlink(path)
                    note_path(company, path, found)
                elif path.is_file():
                    text = path.read_text(errors="replace")
                    for reference in re.findall(r"work/[\w.:@+/-]+", text):
                        if len(reference) <= 4096:
                            note_path(company, company / reference.rstrip(".:"), found)
                else:
                    continue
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
    if goes and any(page.is_file() for record in records(company) for page in record.glob("*.md")):
        keep = named(company)
        for entry in goes:
            if entry.name not in keep:
                shutil.rmtree(entry.path, ignore_errors=True)
