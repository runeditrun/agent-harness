"""Which effort each kind of session runs at, and what model it actually ran on.

A scheduled manager session runs on its Claude connection's own model, at high effort, or medium for customers' messages
alone and for setup. The company's launcher settings name that model outside the seal (launch/company.env CO_MODEL, written into each
Claude connection of the starter settings, which the pool reads again for every session), so a company moves to another
model between two passes without a new harness, and moves back the same way. A route never changes a connection's home,
billing or provider. Claude always
comes first: a Codex connection takes a session, scheduled or setup, when every Claude connection is at its limit, or at a
company with none. passes/routes.log names the connection and the model the CLI itself reported for each session, so a
move to Codex and a model the provider substituted are both seen.
"""
import json

# (model, effort): None for the model is the connection's own.
ROUTES = {
    "manager": {"claude": (None, "high"), "codex": (None, "high")},
    # Setup follows a page (skills/set-up). Codex keeps its own default there.
    "setup": {"claude": (None, "medium"), "codex": (None, None)},
    # Customers' messages alone (run-pass.sh --messages): judged blind, the answers were as good as at high.
    "messages": {"claude": (None, "medium"), "codex": (None, "medium")},
}


def order(mode):
    return lambda kind: kind != "claude"


def choose(mode, kind):
    """(model or None, effort) for this session on this kind of connection. Every connection takes every session, and the
    starter waits for the first with room (poolReadyAt in main.mjs): a rule that bars one here has to bar it there too."""
    return ROUTES[mode][kind]


def ran_model(log_path):
    """The models the agent CLI reported in its final result line, joined; None when it reported none."""
    try:
        lines = log_path.read_bytes().splitlines()
    except OSError:
        return None
    for line in reversed(lines[-50:]):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "result" and isinstance(event.get("modelUsage"), dict):
            return ",".join(sorted(event["modelUsage"])) or None
    return None
