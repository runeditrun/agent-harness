#!/bin/bash
# One guarded provider invocation. The runner owns the lock and supplies the prompt on stdin.
set -euo pipefail
company=$1
record=$2
pass_id=$3
# A specialist can signal only its own children, not another session's process.
case "$pass_id" in manager-*) ;; *) export MANAGER_RUNNER_PID=$$ ;; esac
# The name this session reports under, for door-call.py: a call held for the owner goes on their Today from here.
export RER_SESSION=$pass_id
kind=$RER_AGENT_KIND
binary=$RER_AGENT_BIN
model=$RER_AGENT_MODEL
# The session mode's effort (starter/routes.py); empty keeps the connection's default.
effort=${RER_AGENT_EFFORT:-}
# The selected kind follows this attempt into its rer Business replies. A desktop session brings settings of its own (agent_pool.py).
more=${RER_AGENT_SETTINGS:-}
# A session for customers' messages alone has one page and a shell in place of the CLI's own prompt and tools (run-pass.sh).
page=${RER_AGENT_PAGE:-}
unset RER_AGENT_PAGE
unset RER_AGENT_BIN RER_AGENT_MODEL RER_AGENT_EFFORT RER_AGENT_SETTINGS
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# One protected marker per invocation, independent of wall time, concurrent seats and guard.log.
# Only an evaluated denial (10) leaves it intact on a nonzero hook exit. Both refusals block the tool.
guard_ok=$(mktemp "$company/passes/.tool-guard.XXXXXXXX")
seen=
trap 'rm -f "$guard_ok" ${seen:+"$seen"}' EXIT
if [ -n "${RER_OWNER_SEEN:-}" ]; then
  seen=$(mktemp "$company/passes/.tool-owner.XXXXXXXX")
  printf '%s' "$RER_OWNER_SEEN" > "$seen"
fi
unset RER_OWNER_SEEN
settings=$(python3 -I - "$kind" "$more" "$guard_ok" "$seen" "$here/pass-guard.py" "$company" "$record" "$pass_id" <<'PY'
import json, os, shlex, sys
mode, more, marker, seen, *args = sys.argv[1:]
guard = shlex.join(["python3", "-I", *args, "--runner"])
guard += ' || { [ "$?" = 10 ] || /bin/rm -f ' + shlex.quote(marker) + '; exit 2; }'
commands = {"PreToolUse": guard}
if seen:
    update = os.path.join(os.path.dirname(args[0]), "owner_update.py")
    commands["PostToolUse"] = shlex.join(["python3", "-I", "-B", update, seen])
if mode == "claude":
    # tool-life's shell, named here too: these --settings outrank a CLAUDE_CODE_SHELL in the settings files a desktop session loads.
    shell = os.path.join(os.path.dirname(args[0]), "tool-bash")
    # Denied to every session: the two tools that reach other Claude sessions open on this computer (agent_pool.py OTHER_SESSIONS).
    # A desktop session has settings of its own: it asks nobody, so what they do not allow is refused (agent_pool.py DESKTOP_SETTINGS).
    hooks = {event: [{"matcher": "", "hooks": [{"type": "command", "command": cmd}]}] for event, cmd in commands.items()}
    print(json.dumps({"disableClaudeAiConnectors": True, "syncClaudeAiPlugins": False, "env": {"CLAUDE_CODE_SHELL": shell},
                      "permissions": {"deny": ["SendMessage", "ListAgents"]}, **json.loads(more or "{}"), "hooks": hooks}))
else:
    for event, cmd in commands.items():
        print("hooks." + event + "=[{matcher=\"\",hooks=[{type=\"command\",command=" + json.dumps(cmd) + "}]}]")
PY
)
case $kind in
  claude)
    permission=bypassPermissions
    sources=(--setting-sources "")
    if [ "${RER_DESKTOP_AGENT:-}" = 1 ]; then permission=dontAsk; sources=(); fi
    effort_option=()
    [ -z "$effort" ] || effort_option=(--effort "$effort")
    told=(--append-system-prompt-file "$here/SKILL.md")
    [ -z "$page" ] || told=(--system-prompt-file "$page" --tools Bash)
    # tool-life: what the session's Bash tool shells leave behind ends with it. A TERM waits for it, then exits.
    trap 'exit 143' TERM
    "$here/tool-life" "$company" \
    "$binary" -p --model "${model:-opus}" ${effort_option[@]+"${effort_option[@]}"} --permission-mode "$permission" \
      --output-format stream-json --verbose ${sources[@]+"${sources[@]}"} --strict-mcp-config --no-session-persistence \
      "${told[@]}" --settings "$settings"
    ;;
  codex)
    args=(exec --disable apps --skip-git-repo-check -C "$company" --ephemeral)
    while IFS= read -r setting; do args+=(-c "$setting"); done <<< "$settings"
    if [ "${RER_DESKTOP_AGENT:-}" = 1 ]; then
      [ -z "$model" ] || args+=(--model "$model")
      [ -z "$effort" ] || args+=(-c "model_reasoning_effort=$effort")
    else
      args+=(--model "${model:-gpt-6.3-astra}" --sandbox danger-full-access -c approval_policy=never -c "model_reasoning_effort=${effort:-high}" --ignore-user-config --dangerously-bypass-hook-trust)
    fi
    if [ "${4:-}" = --pool ]; then args+=(--json); fi
    policy=$(cat "${page:-$here/SKILL.md}")
    { printf '%s\n\n' "$policy"; cat; } | "$binary" "${args[@]}" -
    ;;
  *) echo "run-agent.sh: unknown agent kind" >&2; exit 3 ;;
esac
[ -f "$guard_ok" ] || exit 1
