#!/bin/bash
# One guarded provider invocation. The runner owns the lock and supplies the prompt on stdin.
set -euo pipefail
company=$1
record=$2
pass_id=$3
kind=$RER_AGENT_KIND
binary=$RER_AGENT_BIN
model=$RER_AGENT_MODEL
# The selected kind follows this attempt into its rer Business replies.
unset RER_AGENT_BIN RER_AGENT_MODEL
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
settings=$(python3 -I - "$kind" "$here/pass-guard.py" "$company" "$record" "$pass_id" <<'PY'
import json, shlex, sys
mode, *args = sys.argv[1:]
guard = " ".join(map(shlex.quote, ["python3", "-I", *args]))
hook = [{"matcher": "", "hooks": [{"type": "command", "command": guard}]}]
if mode == "claude":
    print(json.dumps({"disableClaudeAiConnectors": True, "syncClaudeAiPlugins": False, "hooks": {"PreToolUse": hook}}))
else:
    print("hooks.PreToolUse=[{matcher=\"\",hooks=[{type=\"command\",command=" + json.dumps(guard) + "}]}]")
PY
)
case $kind in
  claude)
    exec "$binary" -p --model "${model:-opus}" --permission-mode bypassPermissions --output-format stream-json --verbose \
      --setting-sources "" --strict-mcp-config --no-session-persistence \
      --append-system-prompt-file "$here/SKILL.md" --settings "$settings"
    ;;
  codex)
    args=(exec --disable apps --model "${model:-gpt-6.2-astra}" --skip-git-repo-check --sandbox danger-full-access -c approval_policy=never
      -C "$company" --ignore-user-config --ephemeral --dangerously-bypass-hook-trust -c "$settings")
    if [ "${4:-}" = --pool ]; then args+=(--json); fi
    policy=$(cat "$here/SKILL.md")
    { printf '%s\n\n' "$policy"; cat; } | "$binary" "${args[@]}" -
    ;;
  *) echo "run-agent.sh: unknown agent kind" >&2; exit 3 ;;
esac
