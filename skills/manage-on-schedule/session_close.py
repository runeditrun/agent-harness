"""Close one Business session this runner started, the way only the runner can: from how the process ended.

    python3 -I session_close.py SESSION EXIT_STATUS

Prints `finished` when it saved and read back a finished close. It never starts, reopens or sweeps a session: it closes only
a session whose latest state is started or working while the owner has not pressed Stop. Under Pause a session still ends. Pool exit 76 means no connection
was available before work, so there is nothing to close. The selected launcher is the starter's own (RER_STARTER_NODE and
RER_STARTER_RER), or rer for a standalone run with a paired state; with neither it does nothing.

The close names the session's newest report as read (`report` in its read_handover row) in --if-newest, so it is saved only
if nothing newer came in since; a row without `report` closes without it. Exit 3: the Business refused it as
session_changed, so nothing was saved and the newer report stands. Any other failure exits 1 and its outcome is not
known. It sends the close once and never again.
"""
import json
import os
import subprocess
import sys

TIMEOUT = 10


class Changed(Exception):
    """The Business saved nothing: the session has a newer report than the one read."""


def launcher():
    if os.environ.get("RER_STARTER_SETTINGS") or os.environ.get("RER_STARTER_RER"):
        return [os.environ.get("RER_STARTER_NODE", ""), os.environ.get("RER_STARTER_RER", "")]
    if os.environ.get("RER_BUSINESS_STATE_DIR") or os.environ.get("RER_HOME"):
        return [os.environ.get("RER_BIN", "rer")]
    return None


def refusal(out):
    """The code of a refusal rer printed, at the top or under error, else None."""
    try:
        answer = json.loads(out)
    except ValueError:
        return None
    if not isinstance(answer, dict):
        return None
    error = answer.get("error")
    return answer.get("code") or (error.get("code") if isinstance(error, dict) else None)


def call(rer, tool, *args):
    result = subprocess.run([*rer, "business", "call", tool, *args, "--json"], stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=TIMEOUT)
    if result.returncode != 0:
        if result.returncode == 1 and refusal(result.stdout) == "session_changed":
            raise Changed
        raise subprocess.CalledProcessError(result.returncode, tool)
    answer = json.loads(result.stdout)
    if not isinstance(answer, dict) or "status" in answer or "code" in answer:
        raise ValueError
    return answer


def close(session, status):
    rer = launcher()
    if rer is None or status == "76":
        return None
    handover = call(rer, "read_handover")
    rows = [row for row in handover["sessions"] if row["session"] == session]
    states = [row["state"] for row in rows]
    paused = handover["stopped"] is None and isinstance(handover.get("starts_paused"), dict)
    if not (handover["stopped"] is False or paused) or states not in (["started"], ["working"]):
        return None
    seat = session.partition("-")[0]
    state = "finished" if status == "0" else "stopped"
    words = (f"Your {seat} finished this session." if status == "0"
             else f"Your {seat} stopped early because the session could not complete.")
    report = rows[0].get("report")
    if report is not None and not isinstance(report, str):
        raise ValueError
    newest = [] if report is None else ["--if-newest", report]
    # Omit tools entirely. A closing list replaces inventory and can supersede another session's newer check.
    saved = call(rer, "session.report", "--session", session, "--state", state, "--words", words, *newest)
    if saved.get("session") != session or saved.get("state") != state or not saved.get("reported_at"):
        raise ValueError
    return state


if __name__ == "__main__":
    try:
        if close(*sys.argv[1:3]) == "finished":
            print("finished")
    except Changed:
        sys.exit(3)
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        sys.exit(1)
