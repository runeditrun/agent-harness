"""What sessions read goes by itself, customers' messages included: a session's transcript in passes/, and with it the
folder of its own files, work/<pass id>/. passes/transcripts.json says after how many days without a new line (keep_days) and
from when that counts: since for transcripts, work_since for folders. The first session that finds no such file or no
work_since writes it, so nothing from before that session goes: a deletion cannot be undone. If any of it is odd, nothing goes."""
import codecs
from datetime import datetime, timezone
import errno
from functools import lru_cache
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
REFERENCE = re.compile(rf"(?<!\w)(work|record|operations)/|(?<!work/){PASS_ID}/")
COMPONENT = re.compile(r"[^/]+")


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


def note_path(work, here, name, found):
    """Follow one entry of a resolved directory. Count all the work needed along the way,
    including intermediate links. Only inspect metadata on paths leaving and reentering the company."""
    parts, links = [name], 0
    while parts:
        name = parts.pop()
        if name == ".":
            continue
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
    return here


def references(path):
    """Overlap reads so the next block includes the whole path, even if a read ends in a space."""
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as page:
        info = os.fstat(page.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise OSError(errno.EINVAL, "Not a regular page", path)
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        remaining, tail = info.st_size, ""
        while remaining > 0:
            block = page.read(min(remaining, 64 * 1024))
            if not block:
                raise OSError(errno.EIO, "Page shortened while reading", path)
            remaining -= len(block)
            text = tail + decoder.decode(block, final=not remaining)
            # Carry the lookbehind too: "network/status" must not turn into "work/status".
            context = len("work/")
            for match in REFERENCE.finditer(text, context if tail else 0):
                if remaining and match.start() >= len(text) - MAX_REFERENCE:
                    break
                yield match
            tail = text[-MAX_REFERENCE - context:]


def named(company, *, require_page=False):
    """Work needed to open paths in either record. A pass id alone, as in a heading, names no folder.
    For automatic expiry, return None without a top-level markdown page: the record may have moved."""
    company = company.resolve(strict=True)
    roots = {name: company / name for name in ("work", "record", "operations")}
    work, found = roots["work"], set()

    @lru_cache(maxsize=4096)
    def follow(folder, name):
        return note_path(work, folder, name, found)

    @lru_cache(maxsize=128)
    def children(folder):
        # Match actual filenames, longest first. Spaces and punctuation can belong to the name.
        # Even a long sentence after a path costs no extra filesystem probes.
        if folder != company and company not in folder.parents:
            return None, ()
        try:
            names = set(os.listdir(folder))
        except (FileNotFoundError, NotADirectoryError):
            return (), ()
        names.update((".", ".."))
        return names, sorted(set(map(len, names)), reverse=True)

    def trace_reference(match):
        # A pass-id/path without the work/ prefix starts in work.
        folder = roots.get(match[1], work)
        start = match.end() if match[1] else match.start()
        for part in COMPONENT.finditer(match.string, start, match.start() + MAX_REFERENCE):
            raw = part[0]
            names, lengths = children(folder)
            if names is None:
                # A relative path can come back in. Outside, never list the directory.
                # Check only metadata for the written component, up to 255 characters.
                raw = raw.partition("\0")[0].partition("\n")[0][:255]
                lengths = range(len(raw), 0, -1)
            for length in lengths:
                if length > len(raw) or raw[length:length + 1].isalnum():
                    continue
                name = raw[:length]
                if names is not None and name not in names:
                    continue
                target = follow(folder, name)
                if names is None and target is None:
                    continue
                if target is None or name != part[0]:
                    return
                folder = target
                break
            else:
                return

    records = (roots["record"], roots["operations"])
    pending, visited, seen = [], set(), set()
    has_page = False
    for record in records:
        try:
            mode = record.lstat().st_mode
        except FileNotFoundError:
            continue
        if not stat.S_ISDIR(mode):
            raise OSError(errno.ENOTDIR, "Cannot scan the record", record)
        pending.append(record)

    while pending:
        folder = pending.pop()
        if folder in visited:
            continue
        visited.add(folder)
        for name in os.listdir(folder):
            if name == ".git":
                continue
            entry = folder / name
            path, info = entry, entry.lstat()
            if stat.S_ISLNK(info.st_mode):
                path = follow(folder, name)
                if path is None or company not in path.parents:
                    # Skip outside attachments. Losing a Markdown page makes the record incomplete.
                    if name.lower().endswith(".md") or (path and path.suffix.lower() == ".md"):
                        raise OSError(errno.EINVAL, "Cannot scan a linked page", entry)
                    continue
                info = path.lstat()
            if stat.S_ISDIR(info.st_mode):
                # A record directory alias into work exposes the links inside it too.
                # Do not walk other linked directories or the whole work tree.
                if path == entry or work in path.parents:
                    pending.append(path)
            elif not stat.S_ISREG(info.st_mode):
                if name.lower().endswith(".md"):
                    raise OSError(errno.EINVAL, "Not a regular page", entry)
            else:
                if folder in records and name.endswith(".md"):
                    has_page = True
                identity = info.st_dev, info.st_ino
                if identity not in seen:
                    seen.add(identity)
                    for match in references(path):
                        trace_reference(match)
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
