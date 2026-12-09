---
name: manage-on-schedule
description: Keep a company's tools running after set-up. How the company's agents are woken (a daily pass and the tools' events), and what a pass does - health, incidents, releases, backups, usage, expiries - so nothing waits for a person to notice.
---

# manage-on-schedule

**Goal**: every tool up, current, backed up and inside its plan, with problems fixed by agents before a customer or the
person notices. **Why**: the company runs on these tools every day, and nobody else is watching them.

## Your wake

The paired company's [starter](../../starter/README.md) is its one scheduler. It reads the Business handover without
a model, waking a pass for a daily check, changes in health, access or tool choices, and supported Business wakes.
Stop interrupts the pass. While the company's computer is off, work resumes when the computer comes back.

When `release-watch.json` is present, the starter runs `release-watch.py` every ten minutes or on a release wake.
It reads public tags and the publisher's signed release notice without credentials or a model. A release is green
when the notice verifies against the company's `publisher_anchors` with the paired rer and every GitHub run the notice
names as its proof (its signed `provenance.gates`) completed with success; other runs at the commit, such as a demo or
site deploy, are not evidence about the release and are not read. A notice that cannot be verified holds the release,
with the reason in the starter's log. It sends each green release to the same runner and keeps its delivery state. A busy pass or rate limit waits for the next check. Tool
events wake the specialist through the tool's paired door: an Uptime check down, an Oncall incident opened or its
source recovered, a new or regressed Spool issue. The starter finds these tools in `installations.list` by itself (see
its [README](../../starter/README.md)). A chosen tool whose door is not paired (`app.access` answers
`seed_token_unavailable`) wakes the manager once: pair it (`app.pair`; on Run Edit Run's hosting, redeploy the tool in
its environment with the returned `trust_env_file` as an extra `--env-file`, then `app.verify_owner`), check that
`app.access` now answers for the specialist's scopes, and record it. A pairing that is refused stays in the record and
the daily pass tries it again. A paired door that refuses the company's bearer (401) wakes the manager once too: a tool
admits no Business bearer until a company policy has reached it, so read `read_policy`. When it is `null` (a company
whose computer Run Edit Run's set-up host approved has no policy in force until the owner accepts one), propose the
default his Agent policy page already describes, once, as a Today decision (`skills/decide`; the guide's
`policy_revision` need, `based_on` null, a stable `request_id`, `words` and `because` under 240 characters, sent from a
file at a literal path as `--need "$(cat work/<pass id>/policy-need.json)"`, which the command guard reads) with exactly
this document:
`{"schema":"rer-agent-policy/1","catalogue":"rer-agent-classes/1","spend":{"none":true},"rules":[{"id":"company-tools","class":"*","do":"autonomous"},{"id":"payment","class":"money","do":"approval","approver":["role:owner"],"wait":"P1D"},{"id":"provider-consent","class":"gated","do":"blocked"}]}`.
When `decision_answers` shows his Yes and `read_policy` the confirmed revision, call `app.verify_owner` for each paired
tool so the policy reaches it, and check a read through its door. Any source without an event wake stays on the daily
sweep.

For a tool wake, take the shared pass lock and run the named [specialist](../../roles/specialist.md) against the
current records. The wake pass works its events ahead of daily and release work and reports its own Business session.

## A pass

1. The runner holds `passes/.lock` for the pass. A busy starter or release wake retries. Read
   `read_handover`, the record, and local `handover.json` rules. Stop if the Business has stopped or access failed.
2. Report `started`. Read health and the customer page signed out, the version against the runbook, each tool's last
   job, held deliveries and queue. Keep working other tools while you recheck a failure. Sweep each specialist queue
   (`skills/operate`).
3. Work confirmed failures first, then due releases, backups, usage, expiries and the company's requests. Check each
   job's preconditions in the record. Keep unanswered decisions there for the company's decision channel.
4. Use `working` for the final Business summary with checked tool rows, running versions and short notes. Commit the
   private record of the outcome. A quiet pass takes one log line. Stop only your own temporary checks by exact PID.

## Scheduled authority

Use the company's standing access and follow its holds across commands, browser actions, app doors and delegates.
The command guard checks direct calls. Apply these same limits inside scripts and integrations, and keep the runner,
its policy, and the host owner's jobs outside the pass.

- Send no mail or messages to real people. Leave invitations, outside delivery proofs, SendGrid and Twilio alone,
  including their bindings during a roll. Keep the company's existing down-alert heartbeat.
- Leave live cutovers, DNS, Worker routes and custom domains to the owner. Read old tools with GET or HEAD. Leave
  hosts the company marks untouched alone, including reads.
- Leave payments, new provider accounts and keys, passwords and legal commitments to the owner. Use temporary
  credentials through the Business's existing grant.
- Keep customer data in the company's private folder and existing hosting account. Read it in place, emit only
  counts or digests, and keep credentials, contents and sign-in links out of output, reports and repos. Follow the
  company's custody rules for authorised cleanup by exact path.
- Keep project, Worker, D1 and package ids. Stop only the pass's own temporary processes by verified exact PID.
- Report on the Business with `started` or `working` only. Omit `sign_in` and `need` (except the one first-policy
  proposal under "Your wake", which no tool door can work without) and carry forward
  `sign_in_door`. End locally. Record material changes, outstanding decisions and accidental sends in
  `manager-daily.md` for the company's digest, with the date, counts and plain language.

## Incidents

- **Confirm from outside** twice, a minute apart. Several tools down in one account is one cause there: read one row
  through the grant (`code: 7500` is the free daily D1 limit, back at 00:00 UTC; `SELECT 1` proves nothing).
- **Smallest reversible step first**: roll back a deploy, turn a setting back, restart a stuck job, rotate a broken key,
  with a restore point before anything that touches data. Never undo a person's deliberate change silently.
- Prepare status and on-call updates under the company's policy and this pass's authority.
- For an authorised notification drill, create a disabled check against a failure endpoint the team controls. Read
  its effective routes, including team and fallback destinations, before enabling. Use an isolated Oncall source and
  service with suppression and verify the effective paging and member rules. In Lamp check subscriber delivery and
  private operator alerts. Use a private draft and keep automatic intake off unless its exact rules and destinations
  can reach only the recorder. Note the source event, wake and both tool times. Remove the test check, close its alert
  and discard its draft through the tools' own operations.
- Write it up in `incidents/<YYYY-MM-DD>-<slug>.md` with real times, cause, change and undo; tell the person in one line,
  no answer needed, for anything customers met.

## Releases

- Take a newer release only when its publisher's checks passed (a seed's catalogue row: `releasePin.tag`,
  `releaseProvenance.revision`, `releaseProvenance.gates.verify.conclusion`); a security fix on the pass that finds it,
  the rest one tool at a time, held while health fails, an incident is open, or usage is past half a daily limit.
- Check the exact tag, signature and publisher checks. For a roll, wait for active moves to finish, then write
  `Manager restore point <pass id>: <running version>; <state restore point>; <undo>` in the runbook. Merge keeping
  `DIVERGENCE.md` changes, run touched tests and dry run. Recheck the move and deploy under the grant with
  `MANAGER_ROLL=<tool id>` and the existing safe settings. Read back the new commit, the owner's way in and the
  signed-out customer page. On a standalone tool, record how to restore both release and state.
- Roll back by deploying the recorded commit from the checkout holding `.rer/deploy`, never `wrangler rollback`. An
  applied migration stays applied: roll back only to code that reads the current schema, else fix forward; never rename
  a migration applied live.
- **A chosen tool that is not open** (its set-up stopped at a wall, so it never served) is this company's open job, not a
  roll and not the person's. A newer release of that tool, or a fix to the wall the record names, is the cue to run its
  `skills/set-up` again at that release on this pass, from the record's deploy steps, under the grant with
  `MANAGER_ROLL=<tool id>` and the restore point `none (never served); <what the account holds>; <how to remove it>`.
  Its own failing health is why it is due, not a hold. Then `skills/prove-it`, and report it open or the new wall in
  its own words.

## Backups, usage, expiries

- **Before a change** on live D1, the restore point is its Time Travel bookmark (30 days on Workers Paid, 7 on Free),
  never a live `d1 export`, which stalls the tool's other queries for minutes. Where the company keeps data longer, a
  daily export into its own bucket, pruned to its window, and a restore tried monthly in scratch. A real restore keeps
  every good change made since.
- **Usage and expiries**: usage once a day against each daily limit and the spend cap (growth faster than the company
  is a fault to fix: a runaway cron, a table never pruned); the real dates of certificates, domains, keys, invitations
  and the grant, renewed in time. Anything that adds a charge is a payment.

## Runner settings

Set paths and the agent sign-in environment in private `pass.env`. Keep credentials in their existing stores.
`pass-policy.json` can set `untouched_hosts`, `read_only_hosts`, `write_hosts` (exact HTTP write hosts),
`protected_paths` and `protected_tree_patterns` (patterns for capture trees). Its `tools` entries give the
record-relative `runbook`, deploy `references` and `move_markers` (absolute or company-relative). A present marker
is active until its final line starts with `end `. Keep these settings outside the pass's writable configuration.

`release-watch.json` names the tool id, public GitHub `repository` as `owner/name` and the installed stable tag as
`after` (older files also carry `workflow` and `event`, which are ignored: the signed notice names the proof runs).
`pass-policy.json`'s `publisher_anchors` names the company-relative publisher key anchors (rer's production anchors
document) the watcher verifies notices against; the pass guard keeps that file out of a pass's writes. A publisher
that wants more than its `verify` run counted (a tag check, journeys) names each extra run in its producer receipt's
`gates` and in `release.json`'s `provenance.gates` before signing; every named run is required. A named run that GitHub no longer keeps (a definite 404; Actions retention can be as short as three days) does not hold: the signed notice is the proof, and the watcher logs that the run is no longer kept. A named run that exists and is not a success, a rate limit, a 5xx or a timeout still holds and retries. A hosted workflow that already runs the pass directly
uses the same guarded runner and is an alternative to a paired computer's starter.

## Done when

Every tool answers at its recorded version or the report names the problem and what is being done; the record holds
the pass, each restore point and each incident; the next pass will start without anyone starting it.
