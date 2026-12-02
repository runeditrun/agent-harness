#!/bin/bash
# One scheduled manager pass (skills/manage-on-schedule). Usage: run-pass.sh <company folder> [claude|codex]
# The company folder holds pack/ (this pack), record/ (the record), work/, and pass.env (settings only, never a key's value:
# RER_BUSINESS_STATE_DIR, npm_config_cache, RER_BUSINESS_CREDENTIAL_DIR where rer keeps the computer's credential in a folder, and
# PASS_AGENT_FLAGS, extra words for the agent's command, e.g. --setting-sources project,local).
# The pass's agent runs with prompts off: this script, pass.env, pack/ and every folder above them are owned by root and not
# writable by the pass's user (record/, work/ and passes/ are the pass's). Otherwise the pass refuses to start.
set -euo pipefail
refuse() { echo "run-pass.sh: refused: $1" >&2; exit 3; }
not_ours() { [ -f "$1" ] && [ ! -L "$1" ] && [ ! -O "$1" ] && [ ! -w "$1" ]; }
company=$(cd "${1:?usage: run-pass.sh <company folder> [claude|codex]}" && pwd)
agent=${2:-claude}
[ "$(id -u)" -ne 0 ] || refuse "run the pass as its own OS user, never as root"
d=$company; while :; do { [ ! -O "$d" ] && [ ! -w "$d" ]; } || refuse "$d can be changed by $(id -un)"; [ "$d" = / ] && break; d=$(dirname "$d"); done
[ -z "$(find "$company/pack" \( -user "$(id -u)" -o -perm -0002 -o \( -group "$(id -g)" -perm -0020 \) \) -print -quit)" ] || refuse "$company/pack holds files $(id -un) can change"
cd "$company"
umask 077
mkdir -p passes work
# One pass at a time: a second start ends at once.
if ! mkdir passes/.lock 2>/dev/null; then echo "$(date -u +%FT%TZ) a pass is already running" >> passes/skipped.log; exit 0; fi
trap 'rmdir "$company/passes/.lock"' EXIT
if [ -e pass.env ] || [ -L pass.env ]; then
  not_ours pass.env || refuse "$company/pass.env must be a plain file owned by another user (root) and not writable by $(id -un)"
  set -a; . ./pass.env; set +a
fi
log=passes/$(date -u +%Y%m%dT%H%M%SZ)-$agent.log
prompt="You are this company's manager, running one scheduled pass. Read pack/AGENTS.md, pack/roles/manager.md and \
pack/skills/manage-on-schedule/SKILL.md, then run one pass exactly as that skill says, for the company whose record is \
record/ in this folder ($company). Nobody is at the computer: decide inside the access granted, report each owner-only action once with its \
need.default, and end when the pass is reported to the Business and recorded."
case $agent in
  claude) claude -p "$prompt" --model opus --permission-mode bypassPermissions --output-format stream-json --verbose ${PASS_AGENT_FLAGS:-} > "$log" 2>&1 ;;
  codex) codex exec --sandbox danger-full-access -C "$company" ${PASS_AGENT_FLAGS:-} "$prompt" > "$log" 2>&1 ;;
  *) echo "run-pass.sh: agent is claude or codex" >&2; exit 2 ;;
esac
