"""Return changed owner context to this manager's next turn. Never take or answer a request."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from session_close import call, launcher


def snapshot(handover):
    # As in starter/open-now.mjs, leave another computer's work to it. Only the owner's
    # words and their identifiers and status belong here, never a reply or tool output.
    requests = []
    for row in handover.get("requests", []):
        if row.get("state") == "working" and row.get("taken_by_this_computer") is False:
            continue
        if not isinstance(row["id"], str) or not isinstance(row["words"], str):
            raise ValueError
        requests.append({key: row[key] for key in ("id", "asked_at", "state", "words") if key in row})
    direction = handover.get("standing_direction")
    if direction is not None:
        if not isinstance(direction["words"], str):
            raise ValueError
        direction = {key: direction[key] for key in ("revision", "words") if key in direction}
    requests.sort(key=lambda row: (row.get("asked_at") or "", row["id"]))
    current = {"standing_direction": direction, "requests": requests}
    text = json.dumps(current, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest(), text


def changed(handover, seen):
    if handover["stopped"] is True:
        return "The owner pressed Stop. End now."
    paused = handover["stopped"] is None and isinstance(handover.get("starts_paused"), dict)
    if handover["stopped"] is not False and not paused:
        return
    digest, text = snapshot(handover)
    if seen.read() == digest:
        return
    seen.seek(0)
    seen.write(digest)
    seen.truncate()
    # Never give the manager a partial instruction.
    if len(text.encode()) > 8000:
        text = "Run rer business call read_handover --json for the full update."
    return ("The owner's direction or open requests changed. Here is the current view for this computer. "
            "Reconsider affected work under the existing policy. Ask if unclear. Keep unrelated work moving. "
            "Never infer approval or repeat completed actions.\n" + text)


def update(path):
    rer = launcher()
    event = json.load(sys.stdin)
    if not rer or event.get("hook_event_name") != "PostToolUse" or event.get("agent_id"):
        return
    os.chdir(path.parent.parent)
    # Parallel tool calls share one attempt. Serialize the read too, so a slow older result
    # cannot overwrite a newer one. The marker holds only a digest, never the owner's words.
    with os.fdopen(os.open(path, os.O_RDWR | os.O_NOFOLLOW), "r+") as seen:
        fcntl.flock(seen, fcntl.LOCK_EX)
        context = changed(call(rer, "read_handover"), seen)
        if context:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": context}}))


if __name__ == "__main__":
    try:
        if sys.argv[1] == "--initial":
            print(snapshot(json.loads(sys.stdin.read().strip() or "{}"))[0])
        else:
            update(Path(sys.argv[1]))
    except (AttributeError, KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError):
        # A failed read says nothing about what is open. Keep the last comparison for the next tool.
        if sys.argv[1] == "--initial":
            print("unknown")
