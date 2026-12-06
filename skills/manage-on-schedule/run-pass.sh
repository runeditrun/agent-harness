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
  --draft-adoption) [ "$#" -eq 4 ] || refuse "invalid adoption wake" ;;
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
# exits 75 when busy so the starter tries again.
if ! mkdir passes/.lock 2>/dev/null; then
  [ -d passes/.lock ] || refuse "cannot acquire the pass lock"
  echo "$(date -u +%FT%TZ) a pass is already running" >> passes/skipped.log
  [ -z "$trigger" ] || exit 75
  exit 0
fi
cleanup_lock() {
  rm -f "$company/passes/.lock/runner" "$company/passes/.lock/manager" "$company/passes/.lock/happytohelp-take.json" \
    "$company/passes/.lock/spool-manager" "$company/passes/.lock/spool-release.json"
  rmdir "$company/passes/.lock"
}
trap cleanup_lock EXIT
if [ "$trigger" = --release ]; then
  python3 -I "$here/release-watch.py" "$company" --release-ready "$5" "$6" "$7" "$8" || {
    [ "$?" -eq 77 ] && exit 77
    refuse "could not read the release disposition"
  }
fi
readonly starter_node=${RER_STARTER_NODE:-node}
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
# The lock names the runner that holds it and its seat. A take, and the registration of a
# publisher packet, must carry this PID and descend from this runner.
printf '%s %s' "$seat" "$$" > passes/.lock/runner
# Only an ordinary manager can request a take. A wake for a different release
# keeps its own disposition and cannot finalize HappyToHelp as a side effect.
if [ "$seat" = manager ] && [ -n "$starter_settings" ]; then
  if [ "$trigger" != --release ] || [ "$5 $6" = 'happytohelp just-every/run-happytohelp' ]; then
    printf '%s' "$$" > passes/.lock/manager
  fi
  if [ "$trigger" = --release ] && [ "$5 $6" = 'spool just-every/run-spool' ]; then
    printf '%s' "$$" > passes/.lock/spool-manager
    python3 -I -c 'import json,sys; json.dump(dict(zip(("repository","tag","commit","run_url"),sys.argv[1:])),sys.stdout)' \
      "${@:6:4}" > passes/.lock/spool-release.json
  fi
fi
if [ "$trigger" = --draft-adoption ]; then
  [ -n "$starter_settings" ] || refuse "adoption requires paired manager settings"
  "$starter_node" "$here/../../starter/native-draft-setup.mjs" "$starter_settings" --adoption >> "passes/$pass_id.log" 2>&1
  exit $?
fi
private_work=
role=
step=provider
if [ "$trigger" = --specialist ] && [[ $starter_wake =~ ^[a-f0-9]{64}$ ]]; then
  [ -n "$starter_settings" ] || refuse "specialist work requires the starter"
  private_work=$starter_wake
  export RER_SPECIALIST_WORK="$private_work" RER_SPECIALIST_PASS="$pass_id"
  context=$("$starter_node" "$here/../../starter/specialist-door.mjs" prepare "$private_work") || exit $?
  role=${context%%$'\n'*}
  context=${context#*$'\n'}
  pass_id=${context%%$'\n'*}
  [[ $pass_id =~ ^specialist-[0-9]{8}T[0-9]{6}Z$ ]] || refuse "invalid specialist pass"
  context=${context#*$'\n'}
  step=${context%%$'\n'*}
  case "$step" in receipt|provider|account) ;; *) refuse "invalid specialist step" ;; esac
  case "$role" in happytohelp|lamp|spool|uptime|oncall) ;; *) refuse "unknown specialist" ;; esac
  ending="Report the verified native receipt. The locked runner owns the save and its completion."
  if [ "$step" = provider ]; then
    ending="Run node pack/starter/specialist-work.mjs finish from the company folder only after verifying the assigned outcome. A hold stays pending."
  fi
  prompt="Run one scheduled specialist pass for $company, with pass id $pass_id.
Read the local handover rules and respect the scheduled authority and all company holds.
Your assigned work is limited to this private job. Report only verified counts to the manager.
$(cat "$here/../../AGENTS.md" "$here/../../roles/specialist.md" "$here/../operate/SKILL.md" "$here/../../roles/specialists/$role.md")
${context#*$'\n'}
Leave this pass's count-only account in passes/$pass_id.account.json.
$ending"
elif [ "$trigger" = --specialist ]; then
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
Daily account section of the scheduled skill says.
$(cat "$here/../../roles/company-manager.md")"
  if [ -f launch/launch-brief.md ]; then
    prompt+=$'\n'"Read launch/launch-brief.md for the company's completion format. The scheduled authority governs Business reports."
  fi
fi
if [ "$trigger" = --release ]; then
  prompt+=$'\n'"A published release woke this pass: tool $5, publisher $6, tag $7, verified commit $8, run $9.
Check the serving version and the company's roll conditions. For a watched release, record its disposition with
the command in the Releases section of the scheduled skill before you end the pass."
elif [ "$trigger" = --wake ]; then
  prompt+=$'\n'"The Business starter woke this pass: $starter_wake."
  case $starter_wake in *owner_answer*)
    prompt+=$'\n'"The person answered on Today: act on each new answer once, as pack/skills/decide/SKILL.md says, before other work." ;;
  esac
fi
case $agent in claude|codex) ;; *) refuse "agent is claude or codex" ;; esac
attempt=(/bin/bash "$here/run-agent.sh" "$company" "$record" "$pass_id")
status=0
if [ "$step" = account ]; then
  : # The agent finished before an interruption. Merge its original pass account.
elif [ -n "$starter_settings" ]; then
  printf '%s' "$prompt" | python3 -I "$here/../../starter/agent_pool.py" "$starter_settings" "$company/passes/$stamp" -- "${attempt[@]}" --pool || status=$?
else
  printf '%s' "$prompt" | RER_AGENT_KIND="$agent" RER_AGENT_BIN="$agent" RER_AGENT_MODEL='' \
    "${attempt[@]}" > "passes/$stamp-$agent.log" 2>&1 || status=$?
fi
# A take requested on any manager wake finishes after the provider returns. Every
# ordinary manager pass then admits draft work for the serving take when the
# publisher's signed evidence is present, and completes an interrupted seat move.
# The release pass (including explicit legacy reconciliation) never issues a grant.
if [ "$status" -eq 0 ] && [ -n "$starter_settings" ] && [ "$seat" = manager ] && [ -f passes/.lock/manager ]; then
  take=
  if [ -f passes/.lock/happytohelp-take.json ]; then
    take=$(python3 -I -c 'import json, sys; v = json.load(open(sys.argv[1])); print(v["tag"], v["commit"])' passes/.lock/happytohelp-take.json) || take=
  fi
  if python3 -IB "$here/happytohelp_take.py" "$starter_settings" "$starter_node" >> "passes/$pass_id.log" 2>&1; then
    # The .67 showing cue observes only its own take; draft-cut ignores any other release.
    [ -z "$take" ] || /usr/bin/python3 -IB "$here/../../starter/draft-cut.py" take $take || :
  else
    status=78
  fi
  if [ ! -f passes/.lock/happytohelp-take.json ] && [ "$trigger" != --release ]; then
    grant_status=$("$starter_node" "$here/../../starter/native-draft-setup.mjs" "$starter_settings" 2>/dev/null) || grant_status="HappyToHelp grant setup unavailable"
    if [ -n "$grant_status" ]; then printf '%s\n' "$grant_status" >> "passes/$pass_id.log"; fi
  fi
fi
# Every manager pass ends with the runner reading each tool's deployment back and registering the
# publisher packet of its serving take. A take, a return and a handoff that arrived late all
# settle here with no model step. A held registration is logged with its reason (exit 79)
# and never changes the pass's exit or its takes.
if [ "$status" -eq 0 ] && [ -n "$starter_settings" ] && [ "$seat" = manager ]; then
  packets=0
  python3 -IB "$here/publisher_register.py" "$starter_settings" "$starter_node" >> "passes/$pass_id.log" 2>&1 || packets=$?
  [ "$packets" -eq 0 ] || echo "$(date -u +%FT%TZ) publisher packet registration exit $packets" >> "passes/$pass_id.log"
fi
if [ "$status" -eq 0 ] && [ -n "$starter_settings" ] && [ "$seat" = manager ]; then
  if [ "$trigger" != --release ] || [ "$5" = spool ]; then
    spool_status=$("$starter_node" "$here/../../starter/spool-installer.mjs" "$starter_settings" "${@:6:3}" 2>/dev/null) || spool_status="Spool grant setup unavailable"
    if [ -n "$spool_status" ]; then printf '%s\n' "$spool_status" >> "passes/$pass_id.log"; fi
  fi
fi
if [ "$step" = receipt ] && [ "$status" -eq 0 ]; then
  "$starter_node" "$here/../../starter/specialist-door.mjs" agent-done "$private_work" >/dev/null || status=$?
elif [ -n "$private_work" ] && [ "$step" = provider ] && [ "$status" -eq 0 ]; then
  "$starter_node" "$here/../../starter/specialist-door.mjs" report "$private_work" >/dev/null || status=$?
fi
# The day's account takes the runner's own line and the agent's checked lines, still under the pass lock; its outcome never
# changes the pass's exit, which the starter reads.
cause=scheduled
case "$trigger" in
  --release) cause=release ;;
  --specialist) cause=specialist ;;
  --wake) cause=wake; case "$starter_wake" in *'Daily management pass'*) cause=daily ;; esac ;;
esac
if python3 -I "$here/daily-account.py" "$company" "$pass_id" "$cause" "$status" 2>> passes/account-errors.log; then
  if [ "$step" != provider ] && [ "$status" -eq 0 ]; then
    "$starter_node" "$here/../../starter/specialist-door.mjs" report "$private_work" >/dev/null || status=$?
  fi
elif [ "$step" != provider ]; then
  status=78
fi
exit "$status"
