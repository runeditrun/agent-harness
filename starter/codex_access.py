"""Arguments for a Codex session on the owner's own computer.

Left to itself `codex exec` may neither write nor use the web, and nobody is there to ask. What the owner's Connect approval
covers is given inside Codex's own sandbox: the company folder and the temporary folders can be written, and the web used.
A sandbox, network or approval setting of the person's own, or of the folder's or computer's, is kept as it is, and Codex
holds an administrator's requirements over any argument. Codex reads the settings itself, without a model or a sign-in.
Where it gives no clear answer nothing is added.

A scheduled session's guard is a hook given on the command line, and Codex passes over a hook that nobody has reviewed.
So that one hook is named as reviewed, and no other; a session without its guard gets no access either.
"""
import json
import subprocess
import sys
import threading

OPEN = ["-c", 'sandbox_mode="workspace-write"', "-c", "sandbox_workspace_write.network_access=true"]
UNASKED = ["-c", 'approval_policy="never"']
SANDBOX = ("sandbox_mode", "sandbox_workspace_write.network_access", "default_permissions", "permissions")
APPROVAL = ("approval_policy", "approvals_reviewer")


def ask(binary, folder, given, env):
    """The settings Codex would start with in this folder, where each one comes from, and the hooks it finds."""
    requests = [
        {"method": "initialize", "id": 0, "params": {"clientInfo": {"name": "rer-starter", "title": "Run Edit Run", "version": "1"}}},
        {"method": "initialized"},
        {"method": "config/read", "id": 1, "params": {"cwd": folder}},
        {"method": "hooks/list", "id": 2, "params": {"cwds": [folder]}}]
    answers = {}
    with subprocess.Popen([binary, "app-server", *given], cwd=folder, env=env, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as server:
        late = threading.Timer(20, server.kill)
        late.start()
        try:
            server.stdin.write("".join(json.dumps(r) + "\n" for r in requests).encode())
            server.stdin.flush()  # left open: a question whose input has closed is dropped
            for line in server.stdout:
                row = json.loads(line)
                if row.get("id") in (1, 2):
                    answers[row["id"]] = row["result"]
                if len(answers) == 2:
                    break
        finally:
            late.cancel()
            server.kill()
    return answers[1]["config"], answers[1]["origins"], answers[2]["data"][0]["hooks"]


def access(binary, folder, guard=None, env=None):
    """What to add to `codex exec`; `guard` is the setting that names a scheduled session's hook."""
    given = ["-c", guard] if guard else []
    try:
        config, origins, hooks = ask(binary, folder, given, env)
        trusted = []
        if guard:
            hook, = [h for h in hooks if h["source"] == "sessionFlags" and h["enabled"]]
            trusted = ["-c", f'hooks.state={{{json.dumps(hook["key"])}={{trusted_hash={json.dumps(hook["currentHash"])}}}}}']
        project = (config.get("projects") or {}).get(folder) or {}
        own = lambda names: project.get("trust_level") == "untrusted" or any(
            key == name or key.startswith(name + ".") for key in origins for name in names)
        return trusted + ([] if own(SANDBOX) else OPEN) + ([] if own(APPROVAL) else UNASKED)
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
        print(f"Codex gave no clear answer about its settings here ({type(error).__name__}): this session gets nothing beyond them.",
              file=sys.stderr)
        return []


if __name__ == "__main__":
    print(*(arg + "\0" for arg in access(*sys.argv[1:])), sep="", end="")
