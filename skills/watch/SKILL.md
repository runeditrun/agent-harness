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
2. **Outside first**: the public address and health address answer over HTTPS with the version and commit `tools/<job>.md` names. Twice, a minute apart, before calling it down.
3. **The owner's way in still works**: read the latest walkthrough result for it in `tools/<job>.md`, and ask someone who did not make the change to walk it after any change that touches sign-in. A broken way in is an incident.
4. **The tool's own signals since your last pass**: alerts, open outages or incidents, failed or held deliveries, dead-lettered jobs, the last scheduled run, errors in its log stream (a short sample, never while a link is in use).
5. **Must-keeps still hold**: one cheap read per must-keep on the page that shows it (counts only grow; the public page is still public; the person on call now is the one the rota says). A walkthrough by someone who did not build the tool is the full proof; you catch drift between.
6. **Upkeep due**: a new upstream release (a tool in the cloud account: a scheduler may wake a session for it; on one computer: `gh release view --repo "$(git remote get-url upstream)" --json tagName -q .tagName`, the newest release that is not a pre-release: a pre-release is a release whose checks have not passed; never take one), the access expiries below, the last restore point and restore test, usage against the plan (daily, before every first deploy and on every pass for the first day after one: `costs` step 2, the account's sum against each daily limit, read once through the access). For a tool that runs only on one computer, daily: the size of runtime state kept beside its data (trace stores, caches: `du -sk`) and the disk's free space (`df -k`) against the bound and switch `tools/<job>.md` names; past the bound, the clean-up in `backup-and-restore`.
7. **Act**, most urgent first: broken or a must-keep lost → `incident`; a release → `take-update`; anything else → a task with the outcome and why, or do it now if it takes minutes and is yours.
8. **Log one line per pass**, even when all is well (`step: "pass"`, `did: "ok: health 200 v1.4.2, 0 new alerts"`); a problem gets its own `step: "noticed"` line.

## Access expiries (daily)

Every token, sign-in, invitation, key between tools, certificate and domain is read for its real expiry, never from memory: the provider's token verify (`expires_on`), the standing access's state and gap (`rer business call read_handover --json`: it has no expiry and is never asked for; Stop and a disconnect are the owner's), the tool's own invitation and link lists, certificate dates at the public address (`openssl s_client … | openssl x509 -noout -enddate`), the registrar's renewal date. What is yours, renew the tool's own way (mint a link or invitation again into a new 0600 file and tell the person where it is; rotate a key between tools by creating the new one in the issuing tool, piping it into the receiver's secret store, proving one real delivery, then revoking the old one). What only the owner can renew (a provider token, a domain, a paid plan) is one question 14 days ahead, made ready up to his click with a check you run without seeing the value (`creds has NAME`), again at 3 days, never more often. A person who left, a key whose sender is gone and a test account's link are revoked and proved refused in a browser. On a refusal or an unexplained read, confirm with the provider's verify which key and why: a `creds` refusal (exit 125) is the system working, so is an access he ended, and you tell him the words, never another way in. A locked file read by no process its writer knows of shows only that something opened it: treat every locked file written before it as possibly leaked and have each sender replace its own. Log each renewal, rotation and revocation, never a value; the rows are in `shared.md` "Access" (name, kind, holder, where kept, expiry, who can renew).

## Example commands

```bash
curl -sS -o /dev/null -w '%{http_code} %{ssl_verify_result} %{time_total}\n' "https://$HOST/"
curl -sS "https://$HOST/health" | jq -c '{status, version: (.version // .buildVersion), commit: (.commit // .deployment.sourceSha)}'
rer business run --grant "$G" -- wrangler deployments list --name "$WORKER"   # only while a grant is open
gh release view --repo "$(git -C "$COPY" remote get-url upstream)" --json tagName -q .tagName   # not a pre-release
jq -c '.running[] | {pid: .owner.pid, idleTimeout, lastActivity, port}' "$RER_SERVERS_DIR/state.json"   # a local supervisor: named fields only
```

## Traps

- **Several tools down at once in one cloud account** is one cause in the account, not several faults. Read the provider's own refusal before you touch any tool. Run one read that touches a row under the grant (`wrangler d1 execute <db> --remote --command "SELECT COUNT(*) FROM <a small table>"`): `code: 7500` is the account's free daily limit (`costs`, Traps). A `SELECT 1` reads no row and passes, so it proves nothing. That is an incident with the cadence change and the owner's plan question from `costs` step 3; a restart or a redeploy does not bring it back.
- **Known red is not news**: checks expected to fail (named in `tools/<job>.md` with the owner's words) are listed once; report a change in that list.
- **The version can drift without a deploy of yours**: compare the deployed version id with the recorded one, not only that health is 200.
- **Health can say ok while the job is broken** (the cron stopped, deliveries held): read the tool's own last-run and delivery fields.
- **A local supervisor's state file holds its control tokens.** Read it by named fields only (PID, idle timeout, last activity, port), never the whole object, which prints them.
- Read as the operator, never as the owner: his link is his.

## Done when

The pass's log line names the version seen at the public address, the owner's way in (working, or the incident it opened), the new signals and what each became; the daily summary is posted.
