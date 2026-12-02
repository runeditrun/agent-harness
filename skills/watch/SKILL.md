---
name: watch
description: The manager's routine pass over one live tool (health and version, the owner's way in, its own signals, must-keeps, upkeep due), and strategy's daily summary. Use on every scheduled pass and once a day.
---

# watch

Role: manager (each pass, one tool). Read-only calls only: the tool's own health address (`tools/<job>.md`, a seed's `/health`) and pages, the operator's sign-in from its locked file, and the host only through a grant already open for other work (`check-access`, "A cloud grant"): never ask the owner for one just to watch. A refusal is an access item (step 6), never a reason to look for another way in.

## When

Every manager pass, scheduled (`manage-on-schedule`) or woken. A tool in the company's cloud account: when a scheduler outside the session wakes you, your prompt carries what it saw. A tool on one computer: once a day; nothing restarts it between passes (`roles/manager.md` "Starting and stopping a tool").

## Steps

1. **Read what you know**: `tools/<job>.md` (address, live version, known-red list, runbook), your job's log lines since your last pass, your open questions.
2. **Outside first.** Check any customer page signed out and the runbook's `Health:` URL from a separate client (HTTPS for public addresses). Compare the status (200 by default), any recorded redirect target, and the version and commit from health or the deployment record. For a local tool that omits identity fields, verify the running process uses the recorded checkout, compare its source with the runbook and identify any values read from the checkout in the report. Recheck failure a minute later before calling it down.
3. **The owner's way in still works**: read the latest walkthrough result for it in `tools/<job>.md`, and ask someone who did not make the change to walk it after any change that touches sign-in. A broken way in is an incident.
4. **The tool's own signals since your last pass**: alerts, open outages or incidents, failed or held deliveries, dead-lettered jobs, the last scheduled run, errors in its log stream (a short sample, never while a link is in use).
5. **Must-keeps still hold**: one cheap read per must-keep on the page that shows it (counts only grow; the public page is still public; the person on call now is the one the rota says). A walkthrough by someone who did not build the tool is the full proof; you catch drift between.
6. **Upkeep due.** Check the publisher's latest stable release (`manage-on-schedule` step 5), access expiries below, and the last restore point and restore test. For cloud tools check account usage against each daily plan limit (`costs` step 2) daily, before first deploy and on every pass for the first day after it. For local tools compare runtime state (`du -sk`) and free disk (`df -k`) with the runbook's bound and switch. Past the bound, use the clean-up in `backup-and-restore`.
7. **Act**, most urgent first. Use `incident` for a failure or a lost must-keep and `take-update` for an eligible release. Do other work that takes minutes and is yours, or make a task with its outcome and why.
8. **Log one line per pass**, even when all is well (`step: "pass"`, `did: "ok: health 200 v1.4.2, 0 new alerts"`); a problem gets its own `step: "noticed"` line.

## Access expiries (daily)

Every token, sign-in, invitation, key between tools, certificate and domain is read for its real expiry, never from memory: the provider's token verify (`expires_on`), the standing access's state and gap (`rer business call read_handover --json`: it has no expiry and is never asked for; Stop and a disconnect are the owner's), the tool's own invitation and link lists, certificate dates at the public address (`openssl s_client … | openssl x509 -noout -enddate`), the registrar's renewal date. What is yours, renew the tool's own way (mint a link or invitation again into a new 0600 file and tell the person where it is; rotate a key between tools by creating the new one in the issuing tool, piping it into the receiver's secret store, proving one real delivery, then revoking the old one). What only the owner can renew (a provider token, a domain, a paid plan) is one question 14 days ahead, made ready up to his click with a check you run without seeing the value (`creds has NAME`), again at 3 days, never more often. A person who left, a key whose sender is gone and a test account's link are revoked and proved refused in a browser. On a refusal or an unexplained read, confirm with the provider's verify which key and why: a `creds` refusal (exit 125) is the system working, so is an access he ended, and you tell him the words, never another way in. A locked file read by no process its writer knows of shows only that something opened it: treat every locked file written before it as possibly leaked and have each sender replace its own. Log each renewal, rotation and revocation, never a value; the rows are in `shared.md` "Access" (name, kind, holder, where kept, expiry, who can renew).

## Example commands

```bash
set -o pipefail
probe=$(curl -q -sS --max-time 10 -o /dev/null -w '%{http_code} %{redirect_url}' "$HEALTH_URL") &&
  [ "${probe%% *}" = "${EXPECTED_STATUS:-200}" ] &&
  { [ -z "${EXPECTED_REDIRECT:-}" ] || [ "${probe#* }" = "$EXPECTED_REDIRECT" ]; }   # absolute redirect
curl -q -fsS --max-time 10 "$HEALTH_URL" | jq -ec '{status, version: (.version // .buildVersion), commit: (.commit // .deployment.sourceSha)}'   # JSON health
rer business run --grant "$G" -- wrangler deployments list --name "$WORKER"   # only while a grant is open
git ls-remote --exit-code "$UPSTREAM" "refs/tags/$TAG" "refs/tags/$TAG^{}"   # published tag; use the peeled commit for an annotated tag
jq -c '.running[] | {checkout, pid: .owner.pid, idleTimeout, lastActivity, port}' "$RER_SERVERS_DIR/state.json"   # a local supervisor: named fields only
```

## Traps

- **Several tools down at once in one cloud account** is one cause in the account, not several faults. Read the provider's own refusal before you touch any tool. Run one read that touches a row under the grant (`wrangler d1 execute <db> --remote --command "SELECT COUNT(*) FROM <a small table>"`): `code: 7500` is the account's free daily limit (`costs`, Traps). A `SELECT 1` reads no row and passes, so it proves nothing. That is an incident with the cadence change and the owner's plan question from `costs` step 3; a restart or a redeploy does not bring it back.
- **Known red is not news**: checks expected to fail (named in `tools/<job>.md` with the owner's words) are listed once; report a change in that list.
- **Health can say ok while the job is broken** (the cron stopped, deliveries held): read the tool's own last-run and delivery fields.
- **A local supervisor's state file holds its control tokens.** Read it by named fields only (checkout, PID, idle timeout, last activity, port), never the whole object, which prints them.
- Read as the operator, never as the owner: his link is his.

## Done when

The pass's log line names the version seen at the public address, the owner's way in (working, or the incident it opened), the new signals and what each became; the daily summary is posted.
