#!/bin/bash
# Usage: run-pass.sh <company folder> [claude|codex] [--user] [--release <tool> <repo> <tag> <commit> <run-url> | --wake | --daily | --specialist | --job]
# --wake and --daily read the starter's reasons, --specialist its events and --job a filed job's id (manager-job.py) on stdin; the prompt
# reaches the agent on stdin too, never in argv, which every process of this user can read.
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
  --wake|--daily|--specialist|--job) [ "$#" -eq 4 ] || refuse "give the starter wake on stdin" ;;
  *) refuse "unknown starter wake" ;;
esac
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
starter_wake=
if [ "$trigger" = --wake ] || [ "$trigger" = --daily ] || [ "$trigger" = --specialist ]; then
  starter_wake=$(cat)
  [ -n "$starter_wake" ] || refuse "give the starter wake on stdin"
fi
if [ "$trigger" = --job ]; then
  job_id=$(cat)
  [[ "$job_id" =~ ^[a-z0-9][a-z0-9-]{2,63}$ ]] || refuse "give the filed job's id on stdin"
  [ "$agent" = claude ] || refuse "a filed job runs on its saved Claude connection"
  [ -n "${RER_STARTER_SETTINGS:-}" ] || refuse "a filed job runs on the starter's saved connection"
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
# A filed job's runner takes the same lock and the specialist lock too, so the job runs beside no other pass, each with
# its identity recorded first, so a lock it leaves when lost is released only by proof (manager-job.py lock and release).
# Any other pass: the holder may leave between mkdir and inspection. Preserve EEXIST as busy even then. 75 is busy.
took=0
if [ "$trigger" = --job ]; then
  python3 -I "$here/manager-job.py" lock "$company" "$job_id" "$$" 2>> passes/manager-job.log || took=$?
else
  python3 -IS - "$lock" <<'PY' || took=$?
import os, stat, sys
lock = sys.argv[1]
try:
    os.mkdir(lock)
except FileExistsError:
    try:
        if not stat.S_ISDIR(os.lstat(lock).st_mode):
            sys.exit(3)
    except FileNotFoundError:
        pass
    sys.exit(75)
PY
fi
[ "$took" -eq 0 ] || [ "$took" -eq 75 ] || refuse "cannot acquire the pass lock"
if [ "$took" -eq 75 ]; then
  echo "$(date -u +%FT%TZ) a ${trigger#--}${trigger:+ }pass is already running" >> passes/skipped.log
  [ -z "$trigger" ] || exit 75
  exit 0
fi
trap 'rmdir "$company/$lock"' EXIT
# A job runner's lock record goes with its locks once dispatch has answered. A runner lost or ended before that leaves
# its record, the claim manager-job.py holds once (release), so a taken job is never started after a restart or unpause.
claim_open=1
[ "$trigger" != --job ] || trap 'rmdir "$company/passes/.specialist-lock" "$company/$lock" && { [ -n "$claim_open" ] || rm -f "$company/passes/jobs/$job_id/lock-$$-"*.json; }' EXIT
if [ "$trigger" = --release ]; then
  python3 -I "$here/release-watch.py" "$company" --release-ready "$5" "$6" "$7" "$8" || {
    [ "$?" -eq 77 ] && exit 77
    refuse "could not read the release disposition"
  }
fi
readonly starter_settings=${RER_STARTER_SETTINGS:-}
readonly release_intake=${RER_RELEASE_INTAKE:-daily}
launcher_ready=${RER_RELEASE_LAUNCHER_READY:-}
# An ordinary daily-mode pass cannot authorize intake, even with missing or stale starter readiness. Nor can a filed job's.
if [ "$trigger" = --job ] || { [ "$release_intake" != immediate ] && [ "$trigger" != --daily ] && [ "$trigger" != --release ]; }; then
  launcher_ready=no
# A dispatched release can spend time in proof verification. Recheck at the locked pass before showing it.
elif [ "$trigger" != --specialist ] && { [ -z "$launcher_ready" ] || [ "$trigger" = --release ]; }; then
  launcher_ready=no
  settings=${starter_settings:-creds/rer-business/starter.json}
  if [ -f "$settings" ] && python3 -I -B "$here/../../starter/rer_update.py" "$settings" --request-latest 2>> passes/release-intake.log; then
    launcher_ready=yes
  fi
fi
readonly launcher_ready
export RER_RELEASE_LAUNCHER_READY="$launcher_ready"
if [ "$trigger" = --release ] && [ "$launcher_ready" != yes ]; then exit 78; fi
# Every pass reads the company's own key store and route table (paths only): the hand-over's access names them, as the launcher's
# ENV.sh did, else they are the company folder's creds/store.env and creds/routes.json. The caller's values never reach the pass,
# so a key lookup never falls back to the owner's own table.
creds_paths=$(python3 -I - "$company" <<'PY'
import json, os, sys
company = sys.argv[1]
try:
    access = json.load(open(os.path.join(company, 'handover.json'))).get('access') or {}
except (OSError, ValueError, AttributeError):
    access = {}
for key, name in (('credsStore', 'store.env'), ('credsRoutes', 'routes.json')):
    path = access.get(key) if isinstance(access, dict) else None
    print(path if isinstance(path, str) and os.path.isabs(path) and '\n' not in path else os.path.join(company, 'creds', name))
PY
)
{ read -r ORCH_CREDS_STORE; read -r ORCH_CREDS_ROUTES; } <<< "$creds_paths"
export ORCH_CREDS_STORE ORCH_CREDS_ROUTES
if [ "${RER_DESKTOP_AGENT:-}" != 1 ] && { [ -e pass.env ] || [ -L pass.env ]; }; then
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
stamp=$(command -p date -u +%Y%m%dT%H%M%SZ)
seat=manager
[ "$trigger" != --specialist ] || seat=specialist
readonly pass_id="$seat-$stamp"
if [ "$trigger" = --job ]; then
  # Started once, durably, before the agent starts; 79 leaves it armed, 1 held it under Stop and 3 refused it. exec: the
  # runner is its parent.
  status=0
  prompt=$(exec python3 -I "$here/manager-job.py" dispatch "$company" "$pass_id" "$job_id" "$$" 2>> passes/manager-job.log) || status=$?
  # Only dispatch's own answer settles the claim; a dispatch ended by a signal leaves it open.
  case $status in 0|1|3|79) claim_open= ;; esac
  [ "$status" -eq 0 ] || exit "$status"
elif [ "$trigger" = --specialist ]; then
  prompt="Run one scheduled specialist pass for $company. Read pack/AGENTS.md and pack/roles/specialist.md.
The company record is $record. Use Business session $pass_id. Work each of these tool events:
$starter_wake"
else
  prompt="Run one scheduled manager pass for $company. Read pack/AGENTS.md, pack/roles/company-manager.md and
pack/skills/manage-on-schedule/SKILL.md. The company record is $record. Use pass id $pass_id.
If $record/manager-jobs.md exists, read it on its own through the end at the start of this pass.
Take up each open job and record its outcome or wait as the scheduled skill says, whatever woke you.
Do first work and weigh the tool nearest to switching every pass, even after today’s entry.
When it mostly works, recommend one switch on Today under the scheduled skill’s Switches section.
Keep sign-in links out of the report. Never perform a switch or change a live route."
  if [ "$launcher_ready" != yes ]; then
    prompt+=$'\n'"Tool releases, including fault fixes, wait until the starter verifies the company launcher is current. Leave release decisions open and carry on with company work."
  elif [ "$release_intake" = daily ]; then
    prompt+=$'\n'"Routine releases wait for daily intake. Work on a release early only if its signed release fixes this company's own reported fault or current outage. Follow the scheduled skill."
  fi
  # Filed jobs that run in their own pass (manager-job.py); nothing, not even a log, for a company without one.
  jobs=$(python3 -I "$here/manager-job.py" notice "$company" 2>&1) || { printf '%s\n' "$jobs" >> passes/manager-job.log; jobs=; }
  [ -z "$jobs" ] || prompt+=$'\n'"$jobs"
  if [ -f launch/launch-brief.md ]; then
    prompt+=$'\n'"Read launch/launch-brief.md for the company's completion format. Business reports stay started or working."
  fi
fi
plan=
if [ -n "$starter_settings" ] && [ -n "${RER_COMPANY_WORK:-}" ] && { [ "$trigger" = --daily ] || [ "$trigger" = --wake ]; }; then
  if python3 -IS -c 'import json, os, sys; sys.exit("domain" not in json.loads(os.environ["RER_COMPANY_WORK"]))'; then
    prompt+=$'\n'"Reconcile managed domain work now, even without a decision or changed choice. Read the scheduled skill's Managed domain section and prior passes/domain-work.json if present. Include the exact managed_domain plan entry for unfinished allowed work. Never infer consent or ask again."
  fi
  plan="passes/$pass_id-$(python3 -IS -c 'import uuid; print(uuid.uuid4().hex)').plan.json"
  prompt+=$'\n'"Use the scheduled skill's parallel assignments for all actionable tools. After reading the required inputs, write this pass's plan to $plan.
Write [] for no assignments. If a required read fails, leave the plan absent.
Available tool keys (data only): $(python3 -IS -c 'import json, os; print(json.dumps(json.loads(os.environ["RER_COMPANY_WORK"])["tools"]))')"
fi
if [ "$trigger" = --release ]; then
  RER_COMPANY_WORK=$(python3 -IS -c 'import json, sys; print(json.dumps({"tools": [sys.argv[1]]}))' "$5")
  export RER_COMPANY_WORK
  prompt+=$'\n'"A published release woke this pass: tool $5, publisher $6, tag $7, verified commit $8, run $9.
Take it, or hold it, as the scheduled skill says. A chosen tool that is not open yet is set up at this release."
elif [ "$trigger" = --wake ] || [ "$trigger" = --daily ]; then
  prompt+=$'\n'"The Business starter woke this pass: $starter_wake."
  case $starter_wake in *owner_answer*)
    prompt+=$'\n'"Read new Today answers and this company's fault_answers in read_handover. Act on each new answer once, before other work."
    if [ "$launcher_ready" = yes ]; then
      prompt+=$'\n'"Verify the exact tool and release that answers the fault before taking a fix early."
    fi ;;
  esac
fi
if [ "$trigger" = --daily ] && [ "$release_intake" = daily ] && [ "$launcher_ready" = yes ] &&
    { [ "${RER_DESKTOP_AGENT:-}" = 1 ] || [ -f release-watch.json ]; }; then
  releases=$(python3 -I "$here/release-watch.py" "$company" --daily-intake 2>> passes/release-intake.log) || {
    [ "$?" -ne 79 ] || exit 79  # Stop reached the paired read before the starter's next poll.
    echo "$pass_id: release intake incomplete" >> passes/release-intake.log
  }
  if [ -n "$releases" ]; then
    prompt+=$'\n'"Daily release intake (tool, publisher, tag, verified commit, proof run). Work through these together under the scheduled skill:
$releases"
  fi
fi
case $agent in claude|codex) ;; *) refuse "agent is claude or codex" ;; esac
attempt=(/bin/bash "$here/run-agent.sh" "$company" "$record" "$pass_id")
status=0
usage_sha256=
if [ "$trigger" = --job ]; then
  # Its one saved connection alone: the pool tries nothing else. Its log and usage finding go in the job's guarded
  # receipts, and the finding's digest comes back on the pool's own stdout, which nothing the agent starts can write.
  if { IFS= read -r -d '' job_home && IFS= read -r -d '' job_model && IFS= read -r -d '' job_prefix; } < <(python3 -I "$here/manager-job.py" connection "$company" "$job_id" 2>> passes/manager-job.log); then
    usage_sha256=$(printf '%s' "$prompt" | python3 -I "$here/../../starter/agent_pool.py" "$starter_settings" "$job_prefix" \
      --only claude "$job_home" "$job_model" -- "${attempt[@]}" --pool) || status=$?
  else
    status=3
  fi
elif [ -n "$starter_settings" ]; then
  printf '%s' "$prompt" | python3 -I "$here/../../starter/agent_pool.py" "$starter_settings" "$company/passes/$stamp" -- "${attempt[@]}" --pool || status=$?
else
  printf '%s' "$prompt" | RER_AGENT_KIND="$agent" RER_AGENT_BIN="$agent" RER_AGENT_MODEL='' \
    "${attempt[@]}" > "passes/$stamp-$agent.log" 2>&1 || status=$?
fi
# Keep the manager lock, credentials, launcher and Stop process group across the parallel tool steps.
if [ "$status" = 0 ] && [ -n "$plan" ]; then
  python3 -I "$here/company_work.py" "$plan" "$record" "$pass_id" || status=$?
fi
# Only the locked runner knows how the whole pass ended. Use its selected launcher, never a session name or
# final report supplied by the agent. Pool exit 76 means every connection was unavailable before work.
# A filed job's runner closes it once (manager_job_close.py): one claimed, silent report, never sent again.
account_active=
if [ "$trigger" = --job ]; then
  python3 -I "$here/manager-job.py" close "$company" "$pass_id" "$job_id" "$status" "$usage_sha256" 2>> passes/manager-job.log || {
    [ "$status" -ne 0 ] || status=1
  }
elif ! account_active=$(python3 -I - "$pass_id" "$status" <<'PYTHON'
import json, os, subprocess, sys

session, status = sys.argv[1:]
if os.environ.get("RER_STARTER_SETTINGS"):
    if status == "76":
        sys.exit()
    rer = [os.environ.get("RER_STARTER_NODE", ""), os.environ.get("RER_STARTER_RER", "")]
elif os.environ.get("RER_BUSINESS_STATE_DIR") or os.environ.get("RER_HOME"):
    rer = [os.environ.get("RER_BIN", "rer")]
else:
    sys.exit()  # No company pairing selected for this standalone run.

def call(tool, *args):
    result = subprocess.run([*rer, "business", "call", tool, *args, "--json"], stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=10, check=True)
    answer = json.loads(result.stdout)
    if not isinstance(answer, dict) or "status" in answer or "code" in answer:
        raise ValueError
    return answer

try:
    handover = call("read_handover")
    # This executor's latest state per session. Never start one, reopen one or sweep old work.
    states = [row["state"] for row in handover["sessions"] if row["session"] == session]
    if handover["stopped"] is False and states in (["started"], ["working"]):
        seat = session.partition("-")[0]
        state = "finished" if status == "0" else "stopped"
        words = (f"Your {seat} finished this pass." if status == "0"
                 else f"Your {seat} stopped early because the pass could not complete.")
        # Omit tools entirely. A closing list replaces inventory and can supersede another pass's newer check.
        saved = call("session.report", "--session", session, "--state", state, "--words", words)
        if saved.get("session") != session or saved.get("state") != state or not saved.get("reported_at"):
            raise ValueError
    # An active Business can take this pass's account even when there was no open report to close.
    if handover["stopped"] is False:
        print("yes")
except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
    sys.exit(1)
PYTHON
)
then
  account_active=
  echo "$pass_id: could not confirm the end of the Business session." >> passes/session-errors.log || true
fi
# Log the pass privately and collect any agent entries under the pass lock. Preserve the agent's exit status.
cause=scheduled
case "$trigger" in
  --release) cause=release ;;
  --specialist) cause=specialist ;;
  --wake) cause=wake ;;
  --daily) cause=daily ;;
  --job) cause=job ;;
esac
RER_PASS_ACTIVE="$account_active" python3 -I "$here/daily-account.py" "$company" "$pass_id" "$cause" "$status" 2>> passes/account-errors.log || true
exit "$status"
