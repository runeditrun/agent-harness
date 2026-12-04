---
name: operate
description: Do a tool's actual job (answer a ticket, post a status incident, acknowledge a page, triage an error, add a check) through the tool's own agent door, under the company's policy, so every act is the tool's own and shows in its audit.
---

# operate

**Goal**: the tool's work done by agents the way its staff would do it, recorded in the tool as theirs. **Why**: a tool
that is up but whose queue nobody works is not running the business.

## The door

- A seed declares its agent door in `agent-surface.json` at the root of its repository: its seat (`specialist`), each
  tool with its scope and the kinds of risk it carries, and `notTools`, what the door cannot do yet. It serves the door
  as MCP at `<tool address>/mcp`; its `docs/AGENT-DOOR.md` explains it. Read both before your first act.
- **With a Business**, a paired tool's door is reached as the company's agent: `rer business call app.access` with the
  installation and the scopes you need returns a bearer of five minutes and the resource to use it at. Hold it in
  memory only, never in a file, log or message, and ask for a new one when it ends. `seed_token_unavailable` means the
  tool is not paired yet: pair it (`skills/set-up`).
- **Other software**: its own API, with the key the company gave, under the same rules.

## Acting

- **The company's policy answers every act** at the door: autonomous, review, approval or blocked. Autonomous: act.
  Review: it waits in the tool's review queue; go on. Approval: the tool holds it for its named approver; the company
  manager brings it with the day's decisions. Blocked: never routed round. A refusal because the company has not
  answered that kind of act yet, or because agents are paused, is a decision (`skills/decide`), not a retry.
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
