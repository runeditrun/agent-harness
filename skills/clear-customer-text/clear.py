"""What customers wrote and sessions left on this computer: transcripts in passes/ and files in work/.

    python3 -I pack/skills/clear-customer-text/clear.py [COMPANY]            what would go, and what stays and why; deletes nothing
    python3 -I pack/skills/clear-customer-text/clear.py [COMPANY] --clear    deletes it for good: only on the owner's yes
        --also work/NAME                                                     one it keeps, once that work is done

COMPANY is the company folder, else this one. Nothing outside its passes/ and work/ is touched, and no link is followed. It
keeps what a session at work uses, what a session cut in the middle goes on from, comparisons, repositories, and what the
record names.
Exit: 0 done, 1 something could not be deleted, 2 a usage error.
"""
import argparse
import os
from pathlib import Path
import re
import shutil
import sys

sys.dont_write_bytecode = True  # the pack is read-only data: a compiled file in it reads as a change
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "starter"))
from transcripts import NAME  # noqa: E402

COMPARISONS = {"comparisons", "replay"}


def newest(path):
    """When anything in it was last written. A link counts as itself."""
    times = [path.lstat().st_mtime]
    if path.is_dir() and not path.is_symlink():
        for folder, folders, files in os.walk(path):
            times += [os.lstat(os.path.join(folder, name)).st_mtime for name in folders + files]
    return max(times)


def size(path):
    if path.is_symlink() or not path.is_dir():
        return path.lstat().st_size
    return sum(os.lstat(os.path.join(folder, name)).st_size for folder, _, files in os.walk(path) for name in files)


def sort(company):
    """Every transcript and every entry of work/, each with why it stays, or None where it can go."""
    passes, work = company / "passes", company / "work"
    locks = [lock.lstat().st_mtime for lock in (passes / ".lock", passes / ".specialist-lock") if os.path.lexists(lock)]
    began = min(locks, default=None)
    cuts = {cut.name: cut.read_text(errors="replace") for cut in passes.glob(".cut-*.json")}
    unfinished, cut_setup = "".join(cuts.values()), ".cut-setup.json" in cuts
    record = next((company / name for name in ("record", "operations") if (company / name).is_dir()), None)
    named = set()
    for folder, folders, files in os.walk(record) if record else ():
        folders[:] = [name for name in folders if name != ".git"]
        for name in files:
            path = Path(folder, name)
            if path.is_file() and not path.is_symlink() and path.stat().st_size < 2_000_000:
                named |= {found.rstrip(".") for found in re.findall(r"\bwork/([\w.:@+-]+)", path.read_text(errors="replace"))}

    def why(path):
        if began is not None and newest(path) >= began - 1:
            return "a session at work uses it"
        stamp = re.search(r"\d{8}T\d{6}Z", path.name)
        if path.name in unfinished or (stamp and stamp[0] in unfinished) or (cut_setup and path.parent == work and not stamp):
            return "a session cut in the middle goes on from it"
        if path.parent == work and path.name in COMPARISONS:
            return "a comparison may still need it"
        if path.parent == work and not path.is_symlink() and os.path.lexists(path / ".git"):
            return "it is a repository"
        if path.parent == work and path.name in named:
            return "the record names it"
        return None

    logs = [entry for entry in passes.iterdir() if NAME.fullmatch(entry.name) and entry.is_file() and not entry.is_symlink()]
    files = [entry for entry in work.iterdir() if entry.name != "rer-update"] if work.is_dir() else []
    return [(path, why(path)) for path in sorted(logs) + sorted(files)]


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description="Customers' words that sessions left on this computer.")
    parser.add_argument("company", nargs="?", default=".")
    parser.add_argument("--clear", action="store_true", help="delete, for good: only on the owner's yes")
    parser.add_argument("--also", action="append", default=[], metavar="work/NAME", help="one that would stay")
    options = parser.parse_args()
    company = Path(options.company).resolve()
    if not os.path.lexists(company / "pack") or not (company / "passes").is_dir() or any(
            (company / name).is_symlink() for name in ("passes", "work")):
        parser.error(f"{company} is not a company folder with its own passes/ and work/")
    rows = sort(company)
    stays = {f"work/{path.name}": reason for path, reason in rows if reason and path.parent.name == "work"}
    for name in options.also:
        if name not in stays or stays[name].startswith("a session"):
            parser.error(f"--also {name}: " + (stays.get(name) or "not one of those that would stay"))
    goes = [path for path, reason in rows if not reason or f"work/{path.name}" in options.also and path.parent.name == "work"]
    logs = sum(path.parent.name == "passes" for path in goes)
    total = sum(map(size, goes)) / 1e6
    failed = []
    for path in goes if options.clear else ():
        try:
            shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink()
        except OSError:
            failed.append(path)
    names = ", ".join(path.name for path in goes if path.parent.name == "work")
    print(f"{'Deleted' if options.clear else 'Would go'}: {logs} transcript(s) in passes/ and {len(goes) - logs} entries in work/, "
          f"{total:.1f} MB{': ' * bool(names)}{names}.")
    for path, reason in rows:
        if path not in goes:
            print(f"Stays: {path.relative_to(company)}: {reason}.")
    for path in failed:
        print(f"Could not be deleted whole: {path.relative_to(company)}")
    print("Not looked at: the record, and what the company's tools keep themselves.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
