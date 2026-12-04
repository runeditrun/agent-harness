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
It reads public tags and the exact commit's publisher workflow without credentials or a model. It sends each green
release no release hold covers to the same runner and keeps its delivery state. A busy pass or rate limit waits for the next check. Paired, owner-verified tools deliver signed events to the Business. The
[starter](../../starter/README.md) leases each event for its specialist. The daily sweep covers older work
and tools that do not deliver events.

For a tool wake, take the shared pass lock and run the named [specialist](../../roles/specialist.md) against the
current records. The wake pass works its events ahead of daily and release work and reports its own Business session.

## A pass

1. The runner holds `passes/.lock` for the pass. A busy starter or release wake retries. Read
   `read_handover`, the record, and local `handover.json` rules. Stop if the Business has stopped or access failed.
2. Report `started`. Read health and the customer page signed out, the version against the runbook, each tool's last
   job, held deliveries and queue. Keep working other tools while you recheck a failure. Sweep queues without event delivery and work that predates it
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
- Report on the Business with `started` or `working` only. Omit `sign_in` and `need` and carry forward
  `sign_in_door`. End locally. Record material changes, outstanding decisions and accidental sends in
  `manager-daily.md` for the company's digest, with the date, counts and plain language.

## Incidents

- **Confirm from outside** twice, a minute apart. Several tools down in one account is one cause there: read one row
  through the grant (`code: 7500` is the free daily D1 limit, back at 00:00 UTC; `SELECT 1` proves nothing).
- **Smallest reversible step first**: roll back a deploy, turn a setting back, restart a stuck job, rotate a broken key,
  with a restore point before anything that touches data. Never undo a person's deliberate change silently.
- Prepare status and on-call updates under the company's policy and this pass's authority.
- For an authorised notification drill, create a disabled check against a failure endpoint the team controls. Before
  enabling, read both tools fresh: the check's effective routes, including team, fallback and expiry destinations,
  and the on-call source or routing rule, service, suppression, paging and member rules. Enable only when no route,
  fallback, reminder or recovery can reach a real person or a live destination. Isolate it in an on-call service with
  suppression, through its own source or a rule on the existing intake for that exact event key. In Lamp check
  subscriber delivery and private operator alerts. Use a private draft and keep automatic intake off unless its exact
  rules and destinations can reach only the recorder. Note the source event, wake and both tool times. Then restore
  the endpoint, verify the tool's ordinary recovery resolved the alert, and only then remove the exact check, retire
  the temporary routing and discard the draft through the tools' own operations, reading back each result.
- Write it up in `incidents/<YYYY-MM-DD>-<slug>.md` with real times, cause, change and undo; tell the person in one line,
  no answer needed, for anything customers met.

## Releases

- Take a newer release only when its publisher's checks passed (a seed's catalogue row: `releasePin.tag`,
  `releaseProvenance.revision`, `releaseProvenance.gates.verify.conclusion`); a security fix on the pass that finds it,
  the rest one tool at a time, held while health fails, an incident is open, or usage is past half a daily limit.
- **Release holds** are release-wide: the public feed's `releaseHolds[]` (`https://runeditrun.com/data/seeds.json`)
  and the company's `release-holds.json`. A hold holds its tag and every newer tag of that repository until a hold row
  names a `replacement`; take only that exact tag at its exact peeled revision, or a later one. A newer version or a
  row missing from the feed proves nothing: keep every hold the watcher has seen (`passes/release-holds.json`), and when
  the feed cannot be read, keep the known holds and say the read failed. A hold covers the release, not the running
  tool: whether to keep or roll back an installed held version is a separate rollout decision, and a hold on one
  repository never holds another tool's release. `release-watch.py <company> --assess` prints each decision without
  waking a pass.
- Check the exact tag, signature and publisher checks. For a roll, wait for active moves to finish, then write
  `Manager restore point <pass id>: <running version>; <state restore point>; <undo>` in the runbook. Merge keeping
  `DIVERGENCE.md` changes, run touched tests and dry run. Recheck the move and deploy under the grant with
  `MANAGER_ROLL=<tool id>` and the existing safe settings. Read back the new commit, the owner's way in and the
  signed-out customer page. On a standalone tool, record how to restore both release and state.
- Roll back by deploying the recorded commit from the checkout holding `.rer/deploy`, never `wrangler rollback`. An
  applied migration stays applied: roll back only to code that reads the current schema, else fix forward; never rename
  a migration applied live.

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
`protected_paths`, `protected_tree_patterns` (patterns for capture trees) and `held_calls` (Business tool names or
request paths the company holds, refused wherever a command names them). Its `tools` entries give the
record-relative `runbook`, deploy `references` and `move_markers` (absolute or company-relative). A present marker
is active until its final line starts with `end `. Keep these settings outside the pass's writable configuration.

`release-watch.json` names the tool id, public GitHub `repository` as `owner/name`, publisher `workflow` filename,
verification `event` and the installed stable tag as `after`. An optional `release-holds.json` (`{"holds": [{id,
repository, tag, revision, reason, replacement?}]}`) adds the company's own known holds; `RELEASE_HOLDS_URL` replaces
the public feed address. A hosted workflow that already runs the pass directly
uses the same guarded runner and is an alternative to a paired computer's starter.

## Done when

Every tool answers at its recorded version or the report names the problem and what is being done; the record holds
the pass, each restore point and each incident; the next pass will start without anyone starting it.
