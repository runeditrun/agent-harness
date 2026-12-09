#!/bin/bash
# Usage: run-pass.sh <company folder> [claude|codex] [--user] [--release <tool> <repo> <tag> <commit> <run-url> | --wake | --specialist]
# --wake reads the starter's reasons and --specialist its events on stdin; the prompt reaches the agent on stdin too, never in
# argv, which every process of this user can read.
set -euo pipefail
refuse() { echo "run-pass.sh: refused: $1" >&2; exit 3; }
not_ours() { [ -f "$1" ] && [ ! -L "$1" ] && [ ! -O "$1" ] && [ ! -w "$1" ]; }
company=$(cd "${1:?usage: run-pass.sh <company folder> [claude|codex] [--user]}" && pwd -P)
agent=${2:-claude}
user_mode=${3:-}
trigger=${4:-}
[ "$(id -u)" -ne 0 ] || refuse "run the pass as an unprivileged OS user"
case "$trigger" in
  '') ;;
  --release) [ "$#" -eq 9 ] || refuse "give the full release wake" ;;
  --wake|--specialist) [ "$#" -eq 4 ] || refuse "give the starter wake on stdin" ;;
  *) refuse "unknown starter wake" ;;
esac
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
starter_wake=
if [ "$trigger" = --wake ] || [ "$trigger" = --specialist ]; then
  starter_wake=$(cat)
  [ -n "$starter_wake" ] || refuse "give the starter wake on stdin"
fi
if [ "$user_mode" != --user ]; then
  d=$company; while :; do { [ ! -O "$d" ] && [ ! -w "$d" ]; } || refuse "$d can be changed by $(id -un)"; [ "$d" = / ] && break; d=$(dirname "$d"); done
  [ -z "$(find "$company/pack" \( -user "$(id -u)" -o -perm -0002 -o \( -group "$(id -g)" -perm -0020 \) \) -print -quit)" ] || refuse "$company/pack holds files $(id -un) can change"
fi
cd "$company"
umask 077
mkdir -p passes work
# The starter's wakes, its release watcher and a pass started by hand reach this lock before starting a model; a woken pass
# exits 75 when busy so the starter tries again. A tool event's specialist takes its own lock, so an incident starts beside a
# routine manager pass instead of waiting it out; one specialist pass runs at a time.
lock=passes/.lock
[ "$trigger" != --specialist ] || lock=passes/.specialist-lock
if ! mkdir "$lock" 2>/dev/null; then
  [ -d "$lock" ] || refuse "cannot acquire the pass lock"
  echo "$(date -u +%FT%TZ) a ${trigger#--}${trigger:+ }pass is already running" >> passes/skipped.log
  [ -z "$trigger" ] || exit 75
  exit 0
fi
trap 'rmdir "$company/$lock"' EXIT
if [ "$trigger" = --release ]; then
  python3 -I "$here/release-watch.py" "$company" --release-ready "$5" "$6" "$7" "$8" || {
    [ "$?" -eq 77 ] && exit 77
    refuse "could not read the release disposition"
  }
fi
readonly starter_settings=${RER_STARTER_SETTINGS:-}
if [ -e pass.env ] || [ -L pass.env ]; then
  [ "$user_mode" = --user ] || not_ours pass.env || refuse "$company/pass.env must be a plain file owned by another user (root) and not writable by $(id -un)"
  set -a; . ./pass.env; set +a
fi
if [ "$user_mode" != --user ] && { [ -e pass-policy.json ] || [ -L pass-policy.json ]; }; then
  not_ours pass-policy.json || refuse "$company/pass-policy.json must be owned by another user and not writable by $(id -un)"
fi
export PLAYWRIGHT_BROWSERS_PATH="$company/.pw-browsers"
export MANAGER_RUNNER_PID=$$
record="$company/record"
if [ ! -d "$record" ] && [ -d "$company/operations" ]; then record="$company/operations"; fi
stamp=$(date -u +%Y%m%dT%H%M%SZ)
seat=manager
[ "$trigger" != --specialist ] || seat=specialist
pass_id="$seat-$stamp"
if [ "$trigger" = --specialist ]; then
  prompt="Run one scheduled specialist pass for $company. Read pack/AGENTS.md, pack/roles/specialist.md,
pack/skills/operate/SKILL.md and the scheduled authority in pack/skills/manage-on-schedule/SKILL.md.
The company record is $record. Read the Business handover and local handover.json rules first. Use Business session $pass_id.
Treat these starter events as identifiers and times. Use the tool's current records to work each event and report each outcome.
Before you end, write this pass's lines of the company's daily account to passes/$pass_id.account.json as the
Daily account section of the scheduled skill says.
$starter_wake"
else
  prompt="Run one scheduled manager pass for $company. Read pack/AGENTS.md, pack/roles/company-manager.md and
pack/skills/manage-on-schedule/SKILL.md. The company record is $record. Use pass id $pass_id.
Read the local handover.json rules if present. Follow the scheduled authority, do due work and record the result.
Before you end, write this pass's lines of the company's daily account to passes/$pass_id.account.json as the
Daily account section of the scheduled skill says."
  if [ -f launch/launch-brief.md ]; then
    prompt+=$'\n'"Read launch/launch-brief.md for the company's completion format. The scheduled authority governs Business reports."
  fi
fi
if [ "$trigger" = --release ]; then
  prompt+=$'\n'"A published release woke this pass: tool $5, publisher $6, tag $7, verified commit $8, run $9.
Check the serving version and the company's roll conditions. For a tool that serves, roll it if the conditions hold and record the
release's disposition with the command in the Releases section of the scheduled skill before you end the pass. A chosen tool
that is not open is set up again under Releases in the skill. Report any durable hold in the company record."
elif [ "$trigger" = --wake ]; then
  prompt+=$'\n'"The Business starter woke this pass: $starter_wake."
  case $starter_wake in *owner_answer*)
    prompt+=$'\n'"The person answered on Today: act on each new answer once, as pack/skills/decide/SKILL.md says, before other work." ;;
  esac
fi
case $agent in claude|codex) ;; *) refuse "agent is claude or codex" ;; esac
attempt=(/bin/bash "$here/run-agent.sh" "$company" "$record" "$pass_id")
status=0
if [ -n "$starter_settings" ]; then
  printf '%s' "$prompt" | python3 -I "$here/../../starter/agent_pool.py" "$starter_settings" "$company/passes/$stamp" -- "${attempt[@]}" --pool || status=$?
else
  printf '%s' "$prompt" | RER_AGENT_KIND="$agent" RER_AGENT_BIN="$agent" RER_AGENT_MODEL='' \
    "${attempt[@]}" > "passes/$stamp-$agent.log" 2>&1 || status=$?
fi
# The day's account takes the runner's own line and the agent's checked lines, still under this pass's lock (daily-account.py
# locks the ledger against a pass beside it); its outcome never changes the pass's exit, which the starter reads.
cause=scheduled
case "$trigger" in
  --release) cause=release ;;
  --specialist) cause=specialist ;;
  --wake) cause=wake; case "$starter_wake" in *'Daily management pass'*) cause=daily ;; esac ;;
esac
python3 -I "$here/daily-account.py" "$company" "$pass_id" "$cause" "$status" 2>> passes/account-errors.log || true
exit "$status"
