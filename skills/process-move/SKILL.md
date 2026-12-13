---
name: process-move
description: Move existing workflows on Connect and keep them current until the switch.
---

# Move the work

**Find the job.** Refresh `read_handover`. End unless `stopped` is false. Match the exact `wanted` row by
`listing` or `words`. Leave `keep` unchanged. Compare `owner_workflow` with that choice’s runbook each pass,
even without a replacement. An edit supersedes the previous instruction. On clear, stop relying on it
and preserve existing work. Treat `reason` as context. Only `replaces_from: owner` names the owner’s
source. Verify proposed or unattributed `replaces` independently. Respect `move_guidance` within existing
permissions. None of these fields grants access or approves a switch.

Read the tool runbooks, standing answers and
any matching `handover.jobs`, especially `today` (tool, address, usedFor), `dataFrom`, `mustKeep`,
`change` and `scope`. When the source is unclear, trace real intake from the site, record and
connected tools. Confirm the company account before copying anything.

**Read now.** Follow [access limits](../../AGENTS.md#your-access), `decision_rules` and `decision_answers`.
Use authorised exports or read connections (`read_relay` takes `key`, `path` and optional `query`, GET only).
Respect exclusions. Leave old tools live, GET or HEAD only. For private trials use made-up details only.
In those trials skip real data and subscriber carry until the owner approves real use.
Process private data under `work/` (0600 files), never in arguments, prompts, logs, reports or git.
Remove temporary copies.

Find methods in the installed version's docs or code. List and inspect objects for IDs and settings.
Read every page in scope. Treat refused or incomplete reads as gaps. Trace the workflow across tools.

- Route open threads in rule order to queues and assignees, including unmatched mail. Preserve history,
  note visibility and reply drafts.
- Match check targets, intervals, thresholds and maintenance silences to on-call rotations,
  time zones and overrides. Check who gets alerted, when escalation fires and what stops it on
  acknowledgement or recovery.
- Trace signup through deduplication, consent, list and follow-up draft. Preserve pending states
  and suppressions. Carry confirmed subscriptions silently for the same purpose only
  (`mail.subscribers.carry` for a matching relay list with a live sender and proved domain, up to 500
  addresses per call via a private `--args-file`). Reconcile skips and honour opt-outs on either side.

**Save it this pass.** Use the [authorised native or paired interface](../set-up/SKILL.md).
For a seed, `import.start` (`app` = listing, `source` = old tool) only locates the importer.
Stage privately. Skip any write that could send, page, publish or change live routing.

As soon as a destination is ready, carry one in-scope case through, verify it, then finish the rest.
Read existing work first, including partial imports and helper writes. Match by stable source ID or verified
unique equivalent. Create missing dependencies, then rules, links and outstanding work. Apply only
confirmed differences. Preserve newer edits and hold conflicts. After uncertain writes, verify what's
missing before retrying with the same idempotency key where supported.

Read back the saved work and compare normal and exception outcomes across tools using quiet previews
or saved rules. Account for every source item as matched, moved, excluded or blocked. Reconcile counts
and explain gaps. Leave unverified behaviour in `unproved`.

**Continue.** Keep the last verified point, gaps, undo and next action in the tool's runbook.
Note the source cursor, destination IDs and applied changes without customer data. Name missing access.
Give the manager a separate readiness verdict and next executable step for this tool. Keep each
independent move going now through the scheduled assignments. Resume waits when access arrives.
Until switch, catch up from that point each pass. Recheck rules, removals and consent.
Follow [Switches](../manage-on-schedule/SKILL.md#switches) for the proposal and old-tool retention.
Reconcile again before the owner switches on his exact Yes. Hold a changed plan. After switch, work from the
destination and check for stragglers without replaying old work.
