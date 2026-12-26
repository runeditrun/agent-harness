#!/bin/bash
# Usage: run-pass.sh <company folder> [claude|codex] [--user] [--wake | --messages | --beside | --release <tool> <repo> <tag> <commit> <run-url>]
# One session of the company's general manager. --wake reads what woke it on stdin and takes the pass lock; --messages is
# the same for customers' messages alone, with the calls that read them on stdin (starter/messages.mjs); --beside reads tool events on stdin and runs beside any other session under its own lock; --release is the release watcher's; with no
# trigger it is a session started by hand. The prompt reaches the agent on stdin, never in argv, which every process of this
# user can read.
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
  --wake|--messages|--beside) [ "$#" -eq 4 ] || refuse "give the starter wake on stdin" ;;
  *) refuse "unknown starter wake" ;;
esac
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
starter_wake= open_now=
if [ "$trigger" = --wake ] || [ "$trigger" = --messages ] || [ "$trigger" = --beside ]; then
  starter_wake=$(cat)
  # After an empty line comes what is open at the Business, for the prompt alone (starter/open-now.mjs).
  case $starter_wake in *$'\n\n'*) open_now=${starter_wake#*$'\n\n'}; starter_wake=${starter_wake%%$'\n\n'*} ;; esac
  [ -n "$starter_wake" ] || refuse "give the starter wake on stdin"
fi
if [ "$user_mode" != --user ]; then
  d=$company; while :; do { [ ! -O "$d" ] && [ ! -w "$d" ]; } || refuse "$d can be changed by $(id -un)"; [ "$d" = / ] && break; d=$(dirname "$d"); done
  [ -z "$(find "$company/pack" \( -user "$(id -u)" -o -perm -0002 -o \( -group "$(id -g)" -perm -0020 \) \) -print -quit)" ] || refuse "$company/pack holds files $(id -un) can change"
fi
cd "$company"
umask 077
mkdir -p passes work
# The starter's wakes, its release watcher and a session started by hand reach this lock before starting a model; a woken
# session exits 75 when busy so the starter tries again. Tool events take their own lock, so an incident starts beside
# another session instead of waiting it out; one such session runs at a time.
lock=passes/.lock
[ "$trigger" != --beside ] || lock=passes/.specialist-lock
# A computer that lost power leaves this lock behind. The runner and its agent pool keep an exclusive flock on <lock>-holder,
# which names the lock's inode; the kernel lets it go when both have ended. Only a lock named there with no flock left is
# taken over, so an installer's own lock, or one from a runner that named none, is never touched. An ordinary end takes the
# name back first: Linux can give the next lock the same inode, and that one must not look left behind before it is named.
exec 9<>"$lock-holder"
holder() {
  python3 -I - "$lock" "$1" <<'PY'
import fcntl, os, stat, sys
lock, step = sys.argv[1:]
try:
    fcntl.flock(9, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if step == "take":
        info = os.lstat(lock)
        sys.exit(not (stat.S_ISDIR(info.st_mode) and os.pread(9, 32, 0).decode() == str(info.st_ino)))
    os.ftruncate(9, 0)
    os.pwrite(9, str(os.lstat(lock).st_ino).encode(), 0)
except (OSError, ValueError):
    sys.exit(1)
PY
}
if ! denied=$(LC_ALL=C mkdir "$lock" 2>&1); then
  # Its holder can let go before this next look. That lock was busy, not broken, and the starter tries again at its next poll;
  # a refusal would read as a failed session and hold the wake back five minutes.
  [ -d "$lock" ] || { [[ $denied == *'File exists'* ]] && [ ! -e "$lock" ] && [ ! -L "$lock" ]; } || refuse "cannot acquire the pass lock"
  if holder take; then
    echo "$(date -u +%FT%TZ) took over the lock of a session that ended without its runner" >> passes/skipped.log
  else
    echo "$(date -u +%FT%TZ) a ${trigger#--}${trigger:+ }pass is already running" >> passes/skipped.log
    [ -z "$trigger" ] || exit 75
    exit 0
  fi
fi
trap ': > "$company/$lock-holder"; rmdir "$company/$lock"' EXIT
holder name || echo "$(date -u +%FT%TZ) could not name the holder of $lock" >> passes/skipped.log
if [ "$trigger" = --release ]; then
  python3 -I "$here/release-watch.py" "$company" --release-ready "$5" "$6" "$7" "$8" || {
    [ "$?" -eq 77 ] && exit 77
    refuse "could not read the release disposition"
  }
fi
readonly starter_settings=${RER_STARTER_SETTINGS:-}
# A release the watcher dispatched is taken only on a current launcher: the runner checks it under the lock.
if [ "$trigger" = --release ]; then
  settings=${starter_settings:-creds/rer-business/starter.json}
  { [ -f "$settings" ] && python3 -I -B "$here/../../starter/rer_update.py" "$settings" --request-latest 2>> passes/release-intake.log; } || exit 78
fi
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
# A session for tool events can start in the same second as another; its id and logs carry its own seat name.
seat=manager
[ "$trigger" != --beside ] || seat=specialist
readonly pass_id="$seat-$stamp"
# The manager's own skills and tools: each skills/<name>/SKILL.md by its description, and every other entry there by name.
skills=$(python3 -I - "$record/skills" <<'PY'
import os, re, sys
root = sys.argv[1]
try:
    names = sorted(os.listdir(root))
except OSError:
    names = []
for name in names:
    path = os.path.join(root, name)
    page = os.path.join(path, "SKILL.md")
    if os.path.isfile(page):
        try:
            head = open(page, encoding="utf-8", errors="replace").read(4000)
        except OSError:
            head = ""
        found = re.search(r"(?m)^description:\s*(.+)$", head)
        print(f"- {name}/SKILL.md: {found[1].strip() if found else 'no description line'}")
    elif not name.startswith("."):
        print(f"- {name}{'/' if os.path.isdir(path) else ''}")
PY
)
[ -n "$skills" ] || skills="none yet"
prompt="Run one scheduled manager pass for $company: a session of its general manager. Read pack/AGENTS.md, pack/company/README.md and pack/roles/general-manager.md.
The company record is $record. Use pass id $pass_id. Keep this session's files in work/$pass_id/.
Your own skills and tools, in $record/skills/:
$skills"
if [ "$trigger" = --beside ]; then
  prompt+=$'\n'"Tool events woke this session, beside any other session that is running: $starter_wake"
else
  prompt+=$'\n'"Before you end, write the UTC time you want your next session to $record/next-session (the first line, such as 2026-12-20T09:00:00Z): when the next thing is due, up to a week off when nothing is. The owner's words, requests, customers' messages and tool events wake you sooner by themselves, so a look for them is never what is due: what else you would look at again goes on a line of its own under the time, look {\"name\":\"<call>\",\"arguments\":{…}} (Looking is not a session, in your role). Without a time, the next session is a day after this one started. If the owner answered something while you worked, and you read that answer and dealt with it, name its id from decision_answers, or a held call's unambiguous approval id, on a line under it, such as: answered 12 b3315d39-4d7b-4348-9306-3d11a5151ae5. An answer you do not name starts a session of its own, but a yes to a held call that its tool then carries out can start none. Where work of yours goes on only after such a yes, name that call as well: waiting b3315d39-4d7b-4348-9306-3d11a5151ae5. The line counts until the yes comes, whatever later sessions write."
fi
if [ -f launch/launch-brief.md ]; then
  prompt+=$'\n'"Read launch/launch-brief.md for the completion format."
fi
if [ "$trigger" = --release ]; then
  prompt+=$'\n'"A published release woke this pass: tool $5, publisher $6, tag $7, verified commit $8, run $9.
Take it as pack/skills/release/SKILL.md says, or hold it.
This company is set to take every tool release as it publishes: a wake for a release is that work, and its cost is no sign the company is overspending."
elif [ "$trigger" = --wake ]; then
  prompt+=$'\n'"What woke this session: $starter_wake."
  case $starter_wake in *owner_answer*)
    prompt+=$'\n'"The owner answered: act on their new answers (decision_answers, held_call_answers). New fault_answers say what was found in a fault this company reported and the version that fixes it." ;;
  esac
fi
opening="read it with rer business call read_handover --json"
if [ -n "$open_now" ]; then
  opening="$open_now
This is a partial handover. older_decision_answers and older_held_call_answers count omitted rows when space permits. History can be missing without a count. For missing or uncertain history run rer business call read_handover --json before acting."
fi
opening+=$'\n'"Match decisions by card id and the request's class and request_id. Look for the original proposal in the record. Don't reconstruct it from an answer or a follow-up question. A past yes grants no new permission.
Match held_call_answers by exact native_reference. Two installations can share an approval_id and time. If the reference is missing or uncertain, check the tool's record for that installation and reply. Leave unverified details unknown. Only a matching executed outcome or tool confirmation proves execution. Approval and disappearance don't. Never repeat a held call or use an ambiguous id for answered or waiting."
if [ -n "$open_now" ]; then
  prompt+=$'\n'"What was open at the Business when this session started: $opening
After a long wait, check read_handover again before a consequential change."
elif [ "$trigger" = --wake ]; then
  prompt+=$'\n'"What is open with the owner: $opening"
fi
case $agent in claude|codex) ;; *) refuse "agent is claude or codex" ;; esac
if [ "$trigger" = --messages ]; then
  mkdir -p "work/$pass_id"
  printf '%s\n' "$starter_wake" > "work/$pass_id/waiting"
  company_page=$(cat "$here/../../company/README.md")  # a session that cannot read what this company forbids does not start
  prompt="Customers wrote, or the team answered a question you left on a ticket. This session's pass id is $pass_id, and it starts in $company. Keep any file you make in work/$pass_id/.
Read what waits: python3 -I pack/skills/manage-on-schedule/door-call.py happytohelp batch --args-file work/$pass_id/waiting
What is open with the owner: $opening
Your own skills and tools, in $record/skills/:
$skills
What is particular to this company, above your page and every permission there (pack/company/README.md):

$company_page

Your other notes are in $record/. This is company.md, its first 12,000 characters if it is longer:

$(head -c 12000 "$record/company.md" 2>/dev/null || echo 'not written yet')"
  export RER_AGENT_PAGE="$here/../../roles/customer-messages.md"
  mode=messages
fi
attempt=(/bin/bash "$here/run-agent.sh" "$company" "$record" "$pass_id")
status=0
if [ -n "$starter_settings" ]; then
  printf '%s' "$prompt" | RER_SESSION_MODE=${mode:-manager} RER_SESSION_SEAT=$seat python3 -I "$here/../../starter/agent_pool.py" "$starter_settings" "$company/passes/$stamp" -- "${attempt[@]}" --pool || status=$?
else
  printf '%s' "$prompt" | RER_AGENT_KIND="$agent" RER_AGENT_BIN="$agent" RER_AGENT_MODEL='' RER_AGENT_EFFORT='' \
    "${attempt[@]}" > "passes/$stamp-$agent.log" 2>&1 || status=$?
fi
# Only the locked runner knows how the whole session ended. Use its selected launcher, never a session name or
# final report supplied by the agent. Pool exit 76 means every connection was unavailable before work.
# Exit 3: a newer report came in after the runner's read, so its close was not saved; it is never sent again.
closed=0
python3 -I "$here/session_close.py" "$pass_id" "$status" > /dev/null || closed=$?
case $closed in
  0) ;;
  3) echo "$pass_id: the runner's close was not saved, because the session has a newer report." >> passes/session-errors.log || true ;;
  *) echo "$pass_id: could not confirm the end of the Business session." >> passes/session-errors.log || true ;;
esac
exit "$status"
