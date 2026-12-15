#!/bin/bash
# One guarded provider invocation. The runner owns the lock and supplies the prompt on stdin.
set -euo pipefail
company=$1
record=$2
pass_id=$3
# A helper can signal only its own children, not another tool's process.
case "$pass_id" in helper-*) export MANAGER_RUNNER_PID=$$ ;; esac
kind=$RER_AGENT_KIND
binary=$RER_AGENT_BIN
model=$RER_AGENT_MODEL
# agent_pool.py --only names the attempt's one model here; it takes effect only for that same model.
only=${RER_AGENT_ONLY:-}
# The selected kind follows this attempt into its rer Business replies.
unset RER_AGENT_BIN RER_AGENT_MODEL RER_AGENT_ONLY
{ [ "$kind" = claude ] && [ -n "$model" ] && [ "$only" = "$model" ]; } || only=
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# One protected marker per invocation, independent of wall time, concurrent seats and guard.log.
# Only an evaluated denial (10) leaves it intact on a nonzero hook exit. Both refusals block the tool.
guard_ok=$(mktemp "$company/passes/.tool-guard.XXXXXXXX")
trap 'rm -f "$guard_ok"' EXIT
settings=$(python3 -I - "$kind" "$only" "$guard_ok" "$here/pass-guard.py" "$company" "$record" "$pass_id" <<'PY'
import json, shlex, sys
mode, only, marker, *args = sys.argv[1:]
guard = shlex.join(["python3", "-I", *args, "--runner"])
guard += ' || { [ "$?" = 10 ] || /bin/rm -f ' + shlex.quote(marker) + '; exit 2; }'
hook = [{"matcher": "", "hooks": [{"type": "command", "command": guard}]}]
if mode == "claude":
    settings = {"disableClaudeAiConnectors": True, "syncClaudeAiPlugins": False, "hooks": {"PreToolUse": hook}}
    if only:
        # One named model: remove the tools that start a sub-agent or another model's reader or search.
        settings["permissions"] = {"deny": ["Agent", "Task", "WebFetch", "WebSearch"]}
    print(json.dumps(settings))
else:
    print("hooks.PreToolUse=[{matcher=\"\",hooks=[{type=\"command\",command=" + json.dumps(guard) + "}]}]")
PY
)
case $kind in
  claude)
    permission=bypassPermissions
    sources=(--setting-sources "")
    if [ "${RER_DESKTOP_AGENT:-}" = 1 ]; then permission=dontAsk; sources=(); fi
    "$binary" -p --model "${model:-opus}" --permission-mode "$permission" --output-format stream-json --verbose \
      ${sources[@]+"${sources[@]}"} --strict-mcp-config --no-session-persistence \
      --append-system-prompt-file "$here/SKILL.md" --settings "$settings"
    ;;
  codex)
    args=(exec --disable apps --skip-git-repo-check -C "$company" --ephemeral -c "$settings")
    if [ "${RER_DESKTOP_AGENT:-}" = 1 ]; then
      [ -z "$model" ] || args+=(--model "$model")
    else
      args+=(--model "${model:-gpt-6.3-astra}" --sandbox danger-full-access -c approval_policy=never -c model_reasoning_effort=high --ignore-user-config --dangerously-bypass-hook-trust)
    fi
    if [ "${4:-}" = --pool ]; then args+=(--json); fi
    policy=$(cat "$here/SKILL.md")
    { printf '%s\n\n' "$policy"; cat; } | "$binary" "${args[@]}" -
    ;;
  *) echo "run-agent.sh: unknown agent kind" >&2; exit 3 ;;
esac
[ -f "$guard_ok" ] || exit 1
