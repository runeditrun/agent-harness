#!/bin/bash
# One scheduled manager pass. Usage: run-pass.sh <company folder> [claude|codex] [--user]
# See manage-on-schedule for the folder layout and pass.env. PASS_AGENT_FLAGS supplies extra agent arguments.
# Without --user, keep the shared operator's protected pack, settings and directories.
set -euo pipefail
refuse() { echo "run-pass.sh: refused: $1" >&2; exit 3; }
not_ours() { [ -f "$1" ] && [ ! -L "$1" ] && [ ! -O "$1" ] && [ ! -w "$1" ]; }
company=$(cd "${1:?usage: run-pass.sh <company folder> [claude|codex] [--user]}" && pwd)
agent=${2:-claude}
[ "$(id -u)" -ne 0 ] || refuse "run the pass as an unprivileged OS user"
if [ "${3:-}" != --user ]; then
  d=$company; while :; do { [ ! -O "$d" ] && [ ! -w "$d" ]; } || refuse "$d can be changed by $(id -un)"; [ "$d" = / ] && break; d=$(dirname "$d"); done
  [ -z "$(find "$company/pack" \( -user "$(id -u)" -o -perm -0002 -o \( -group "$(id -g)" -perm -0020 \) \) -print -quit)" ] || refuse "$company/pack holds files $(id -un) can change"
fi
cd "$company"
umask 077
mkdir -p passes work
# One pass at a time: a second start ends at once.
if ! mkdir passes/.lock 2>/dev/null; then echo "$(date -u +%FT%TZ) a pass is already running" >> passes/skipped.log; exit 0; fi
trap 'rmdir "$company/passes/.lock"' EXIT
if [ -e pass.env ] || [ -L pass.env ]; then
  [ "${3:-}" = --user ] || not_ours pass.env || refuse "$company/pass.env must be a plain file owned by another user (root) and not writable by $(id -un)"
  set -a; . ./pass.env; set +a
fi
export PLAYWRIGHT_BROWSERS_PATH="$company/.pw-browsers"
log=passes/$(date -u +%Y%m%dT%H%M%SZ)-$agent.log
prompt="You are this company's manager, running one scheduled pass. Read pack/AGENTS.md, pack/roles/manager.md and \
pack/skills/manage-on-schedule/SKILL.md, then run one pass exactly as that skill says, for the company whose record is \
record/ in this folder ($company). Use the company's standing access and record the result and report it to the Business when connected."
case $agent in
  claude) claude -p "$prompt" --model opus --permission-mode bypassPermissions --output-format stream-json --verbose ${PASS_AGENT_FLAGS:-} > "$log" 2>&1 ;;
  codex) # macOS: Codex in a terminal writes only in the company folder (including .pw-browsers), npm's and Wrangler's cache folders, and the computer's temporary folders, with any site; elsewhere full access
    if [ "$(uname)" = Darwin ]; then access=(--sandbox workspace-write -c approval_policy=never -c sandbox_workspace_write.network_access=true
      --add-dir "$HOME/.npm" --add-dir "$HOME/Library/Preferences/.wrangler"); else access=(--sandbox danger-full-access); fi
    codex exec --skip-git-repo-check "${access[@]}" -C "$company" ${PASS_AGENT_FLAGS:-} "$prompt" > "$log" 2>&1 ;;
  *) echo "run-pass.sh: agent is claude or codex" >&2; exit 2 ;;
esac
