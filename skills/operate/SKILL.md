---
name: operate
description: Do a tool's actual job (answer a ticket, post a status incident, acknowledge a page, triage an error, add a check) through the tool's own agent door, under the company's policy, so every act is the tool's own and shows in its audit.
---

# operate

**Goal**: the tool's work done by agents the way its staff would do it, recorded in the tool as theirs. **Why**: a tool
that is up but whose queue nobody works is not running the business.

## The door

For scheduled private specialist work, start with [the assigned seat](../../roles/specialist.md#scheduled-private-work).
Use the serving tool's authorized in-tool job and the scope assigned to that work. Its privacy and delivery limits apply
even where the general operating paths below support more actions.

- A seed declares its agent door in `agent-surface.json` at the root of its repository: its seat (`specialist`), each
  tool with its scope and the kinds of risk it carries, and `notTools`, what the door cannot do yet. It serves the door
  as MCP at `<tool address>/mcp`. Read the declaration and the installed release's agent-door guide before your first act.
- **With a Business**, call `rer business call app.access` for the seed and use `installation_id` to select the
  intended installation if needed. Request only the documented `scopes` for the calls this job needs. The result
  gives the resource and a five-minute bearer. Keep it in memory only, out of files, logs and messages, and renew
  it only if the job still needs access. For `seed_token_unavailable`, follow the returned reason below.
- **Other software**: its own API, with the key the company gave, under the same rules.

## Check a local tool

Read the runbook's start command, port assignments and user URL. On restart, use the company's assigned
`CO_PORTS` for every listener, including the upstream and proxy admin. Give each listener a distinct
`127.0.0.1` port and exclude port 0. See [local setup](../set-up/SKILL.md#start-a-local-tool) for the Vite,
Caddy and Uptime Kuma settings and Kuma's health check.

For a managed seed in a sealed starter session, start it from the company folder with
`python3 -I pack/starter/tool-start.py ./<seed> dev` or `preview`. Stop it with the same command and
`--stop` after the verb. Reuse the same checkout path so rer finds its saved ports, registry and job queue.

Run the tool's own health check, then check the app through the URL and route the user actually uses,
through the proxy where configured. Verify the expected page or API response and that the user's task can
proceed. A static asset returning HTTP 200 is insufficient. If either check fails, record the failure and keep
the tool held.

## Business access readiness

Pairing links the installation. The installing agent's `app.receipt` connects it ([set-up](../set-up/SKILL.md)).
Owner claim verifies the tool's native owner. It follows the receipt whenever the release has an owner check
(`self_host.owner_check` in `installation.status` is not `false`), because the Business sends settings and agent
policy only to a claimed app. Settings delivery has its own receipt. Call `app.verify_owner` under setup authority and
read the error or `settings.state` and `settings.code` alongside `app.owner.claimed`. A tool whose release has no
owner check is never claimed. That is not the owner's task, and it cannot use `app.access` or the paired
import. Its profile is yours to write and read back ([set-up](../set-up/SKILL.md)), and the company's policy
reaches it through you: read `read_policy` (the Business-wide credential; a task token is refused) and give each
specialist the rules for that tool's acts with its assignment, to answer as the door would ([Acting](#acting)).

- `no-linked-installation` calls for checking the Business and intended installation, then pairing if needed
  ([set-up](../set-up/SKILL.md)). `owner-not-claimed` calls for completing the tool's supported owner claim. If
  `app.verify_owner` refuses the claim, follow its reason and the release's native owner claim path, and bring it to
  the owner only when no one but the owner can do it.
- `settings.state: pending` with `settings.code: import-door-off` on a claimed installation points to the tool's
  effective import setting. Follow the installed release's documented settings path with its required sponsor role
  and authorized session, only when company policy and the current run permit the change. Preserve an owner's
  opt-out and any policy hold. Record the reason and who can act. The owner handles their own sign-in and approval.
- Oncall's owner uses **Sign-in settings**, **Allow Business imports**, then **Save import settings**.
  `RER_IMPORT_DOOR=on` supplies a first-run default. Check the saved setting on an already-claimed install.
  For a job that only calls `oncall.alerts.list`, request `incidents:read`.
  [Oncall move-in guide](https://github.com/just-every/run-oncall/blob/v0.5.58/MOVE-IN.md#optional-business-imports),
  [Oncall agent guide](https://github.com/just-every/run-oncall/blob/v0.5.58/docs/agents.md#read-alerts)
- Uptime's owner uses **Settings → Integrations → Business imports** and **Allow owner-approved imports from Business**.
  [Uptime move-in guide](https://github.com/just-every/run-uptime/blob/v0.5.55/docs/moving-from-uptimerobot.md#owner-approved-moves-through-business)

After an authorized change, call `app.verify_owner` again. Confirm `settings.state: delivered` and record its
revision before requesting job-scoped access. For another pending or failed result, follow its actual code and
report what remains held. Enabling access and receiving a bearer leave adoption, undo and any live switch subject
to their own sponsor and policy checks.

## Acting

- **The company's policy answers every act** at the door: autonomous, review, approval or blocked. Autonomous: act.
  Review: it waits in the tool's review queue; go on. Approval: the tool holds it for its named approver; the company
  manager brings it with the day's decisions. Blocked: never routed round. A refusal because the company has not
  answered that kind of act yet, or because agents are paused, is a decision (`skills/decide`), not a retry. An
  unclaimed tool has no door to answer (the Business sends it no policy): the manager's `read_policy` answers,
  the same way.
- **One act once**: retry with the same mutation key, so a timeout never becomes two replies or two incidents.
- **An act the door lacks** (`notTools`): do it as the tool's staff would, on its signed-in pages as the agents'
  operator, under the same policy for that kind of act, if those pages and access exist. An unpaired tool or a
  missing agent door does not confer access. Record a blocked act and keep working the available queue.
- **Catch up from the tool's events** where its door lists them (`*.events.list`), from the cursor your runbook keeps,
  so a missed wake loses nothing.
- **Proof of an act is the tool's own record of it**: the reply in the conversation, the incident on the public page, the
  acknowledgement, the issue's new state. Use the company's Activity where the tool publishes it.

## The job, per tool

- **Support**: answer from the help articles, the customer's history and the saved replies; never promise a refund, a
  date or a change the company has no rule for; tag and assign so its reports stay true.
- **Status**: use the failed check or declared incident to find the affected page and components. Check the source
  identifier against existing drafts, then save a private draft with the observed impact and time. Keep components,
  public history and delivery unchanged until publication is authorised. Read back the draft before reporting a save.
  In a published incident, describe the impact customers notice and resolve once checks are green again.
- **On-call**: read the specific alert, its trigger and any linked incident. Acknowledge the incident within the rota's
  target where policy allows. Keep an intentionally suppressed alert internal. If an alert is already present, work
  it under its existing source and key. An alert without a linked incident is acknowledged only if the tool supports it.
  Escalate what needs a human through the company manager when the pass has no authority to deliver a page.
- **Errors**: one issue per cause, a regression tied to its release; a code fix goes through `skills/set-up`.
- **Uptime**: every address customers use is checked; a flapping check is tuned, never silenced without a note.

## Done when

The tool's own record shows each act, its queue holds nothing past the company's target, and the runbook keeps the
cursor and what the next shift should know.
