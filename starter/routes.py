"""Which effort each kind of session runs at, and what model it actually ran on.

A scheduled manager session runs on its Claude connection's own model, at high effort. The company's launcher settings
name that model outside the seal (launch/company.env CO_MODEL, written into each Claude connection of the starter
settings, which the pool reads again for every session), so a company moves to another model between two passes without
a new harness, and moves back the same way. A route never changes a connection's home, billing or provider. A Codex
connection takes a scheduled session only at a company with no Claude connection; elsewhere the pool passes over it and
says so in passes/routes.log, beside the model the CLI itself reported for each session, so a model the provider
substituted is seen.
"""
import json

# (model, effort): None for the model is the connection's own.
ROUTES = {
    "manager": {"claude": (None, "high"), "codex": (None, "high")},
}


def order(mode):
    return lambda kind: kind != "claude"


def choose(mode, kind, kinds):
    """(model or None, effort) for this session on this kind of connection, or None when the kind takes no such session.
    kinds is every kind the company has connected: beside a Claude connection, Codex takes none. The starter waits for the
    same connections (takers in main.mjs), so change both together."""
    if kind != "claude" and "claude" in kinds:
        return None
    return ROUTES.get(mode, {}).get(kind)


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
