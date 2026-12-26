"""What sessions read goes by itself, customers' messages included: a session's transcript in passes/, and with it the
folder of its own files, work/<pass id>/. passes/transcripts.json says after how many days without a new line (keep_days) and
from when that counts: since for transcripts, work_since for folders. The first session that finds no such file or no
work_since writes it, so nothing from before that session goes: a deletion cannot be undone. If any of it is odd, nothing goes."""
import codecs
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
MAX_REFERENCE = 4096
TIME = "%Y-%m-%dT%H:%M:%SZ"
STAMP = "%Y%m%dT%H%M%SZ"
# The names agent_pool.py and run-pass.sh give one.
NAME = re.compile(r"(?:\d{8}T\d{6}Z|setup)-(?:.+-)?(?:claude|codex)\.log")
PASS_ID = r"(?:manager|specialist)-\d{8}T\d{6}Z"  # run-pass.sh
REFERENCE = re.compile(rf"(?:work/|{PASS_ID}/)[\w.:@+/-]+")
NEXT_WORD = re.compile(r" +([\w.:@+/-]+)")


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
    A link can leave the company and come back. Inspect only path metadata along the way,
    and only return a path whose final location is inside the company."""
    work, here = company / "work", company
    parts = list(reversed(path.relative_to(company).parts))
    links = 0
    while parts:
        name = parts.pop()
        if name == "..":
            here = here.parent
            continue
        entry = here / name
        try:
            mode = entry.lstat().st_mode
        except OSError as error:
            if error.errno in (errno.ENOENT, errno.ENOTDIR, errno.ENAMETOOLONG):
                return
            raise
        if here == work:
            found.add(name)
        if not stat.S_ISLNK(mode):
            if parts and not stat.S_ISDIR(mode):
                return
            here = entry
            continue
        links += 1
        if links > 40:  # A cycle, or too many links to open.
            return
        target = Path(os.readlink(entry))
        if target.is_absolute():
            here = Path("/")
            target = target.relative_to(target.anchor)
        parts.extend(reversed(target.parts))
    if company in here.parents:
        return here


def note_names(text, found, complete=True):
    for match in re.finditer(r"work/([\w.:@+-]+)", text):
        if complete or match.end() < len(text):
            found.add(match[1].rstrip(".:"))
    found.update(re.findall(rf"(?<=work/){PASS_ID}|{PASS_ID}(?=/)", text))


def note_references(company, text, found, complete):
    """Trace work/name and the shorter pass-id/name. In prose a space may belong to the filename."""
    for match in REFERENCE.finditer(text):
        start, end = match.span()
        if not complete and start >= len(text) - MAX_REFERENCE:
            break  # The next block will include the whole reference, even if this one ends in a space.
        base = company if match[0].startswith("work/") else company / "work"
        # Try the longest spelling first. A shorter prefix may itself be an unrelated link.
        ends = []
        while end - start <= MAX_REFERENCE:
            ends.append(end)
            word = NEXT_WORD.match(text, end)
            if not word or REFERENCE.match(word[1]):
                break
            end = word.end()
        for end in reversed(ends):
            if note_path(company, base / text[start:end].rstrip(".:"), found) is not None:
                break


def note_page(company, path, found):
    """A linked page may be large. Scan at most its initial size, overlapping reads so a path can span two."""
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as page:
        info = os.fstat(page.fileno())
        if not stat.S_ISREG(info.st_mode):
            return
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        remaining, tail = info.st_size, ""
        while remaining > 0:
            block = page.read(min(remaining, 64 * 1024))
            if not block:
                raise OSError(errno.EIO, "Page shortened while reading", path)
            remaining -= len(block)
            text = tail + decoder.decode(block, final=not remaining)
            note_names(text, found, complete=not remaining)
            note_references(company, text, found, complete=not remaining)
            tail = text[-MAX_REFERENCE:]


def named(company, *, require_page=False):
    """Work named by path in either record. A pass id alone, as in a heading, names no folder.
    For automatic expiry, return None without a top-level markdown page: the record may have moved."""
    company = company.resolve(strict=True)
    found, seen, has_page = set(), set(), False
    for record in (company / "record", company / "operations"):
        # os.walk follows a link at its starting point. Skipping it would give both callers an incomplete list.
        try:
            mode = record.lstat().st_mode
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(mode):
            raise OSError(errno.ELOOP, "Cannot scan a linked record", record)
        if not stat.S_ISDIR(mode):
            raise OSError(errno.ENOTDIR, "Cannot scan the record", record)
        for folder, folders, files in os.walk(record, onerror=fail):
            folder = Path(folder)
            folders[:] = [name for name in folders if name != ".git"]
            for name in folders + files:
                path = folder / name
                info = path.lstat()
                if stat.S_ISLNK(info.st_mode):
                    note_names(os.readlink(path), found)
                    path = note_path(company, path, found)
                    if path is None:
                        continue
                    info = path.lstat()
                if not stat.S_ISREG(info.st_mode):
                    continue
                if folder == record and name.endswith(".md"):
                    has_page = True
                # Trace every link, but read even a large page only once through all its names.
                identity = info.st_dev, info.st_ino
                if identity not in seen:
                    seen.add(identity)
                    note_page(company, path, found)
    return found if has_page or not require_page else None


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
    keep = named(company, require_page=True) if goes else None
    if keep is not None:
        for entry in goes:
            if entry.name not in keep:
                shutil.rmtree(entry.path, ignore_errors=True)
