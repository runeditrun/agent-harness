"""Old transcripts go by themselves: each holds all a session read, customers' messages included. passes/transcripts.json says
after how many days without a new line (keep_days) and from when that counts (since). The first session that finds no such file
writes it, so nothing from before that session goes: a deletion cannot be undone. If either is missing or odd, nothing goes."""
from datetime import datetime, timezone
import json
import os
import re
import time

KEEP_DAYS = 30
TIME = "%Y-%m-%dT%H:%M:%SZ"
# The names agent_pool.py and run-pass.sh give one.
NAME = re.compile(r"(?:\d{8}T\d{6}Z|setup)-(?:.+-)?(?:claude|codex)\.log")


def clear(passes):
    now = time.time()
    try:
        with (passes / "transcripts.json").open("x") as rule:
            json.dump({"keep_days": KEEP_DAYS, "since": time.strftime(TIME, time.gmtime(now))}, rule)
        return
    except FileExistsError:
        pass
    except OSError:
        return
    try:
        rule = json.loads((passes / "transcripts.json").read_text())
        days, since = rule["keep_days"], datetime.strptime(rule["since"], TIME).replace(tzinfo=timezone.utc).timestamp()
        if type(days) is not int or not 1 <= days <= 3650:
            return
        # A session cut in the middle still has to go on from its own (agent_pool.py).
        unfinished = "".join(cut.read_text() for cut in passes.glob(".cut-*.json"))
        old = [entry.path for entry in os.scandir(passes) if NAME.fullmatch(entry.name) and entry.is_file(follow_symlinks=False)
               and since < entry.stat().st_mtime < now - days * 86400 and entry.name not in unfinished]
    except (OSError, ValueError, KeyError, TypeError):
        return
    for path in old:
        try:
            os.unlink(path)
        except OSError:
            pass
