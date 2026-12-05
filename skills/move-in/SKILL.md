---
name: move-in
description: Move a company's records, people, rules and subscribers through the new tool's import door, prove undo, reconcile counts and prepare the live switch.
---

# move-in

## Read and map

- Read the source through an existing read-only grant or export. Use the incremental export when the ordinary listing
  omits archived records. Reconcile the full source count and keep the export intact. Provider sign-in and consent are
  the owner's.
- Match people by source ID. Keep historical authors and empty assignments as they are. Hold unverified staff with
  no access, invites or second admin. Carry confirmed subscribers as subscribed without asking again, and recheck
  their state before loading. Preserve rule boundaries and alert recipients, and record any differences.

## Review and apply

- Use the tool's import door (`rer business import start <app>` when paired). For an unpaired tool, use the existing
  operator grant to mint a no-mail owner sign-in with `rer signin`, then use the Move in page or its API. Find the
  supported door in the tool's docs or `importers.json`. `rer import` restores the same software's archive.
- For a PagerDuty workspace move into Oncall, follow [Restore Oncall before adopting PagerDuty](oncall-restore.md).
- Before the first upload, record native counts and a restore point (a Time Travel bookmark on D1). Dry run in
  scratch and read a record of each kind on its page. Upload and review each batch. Apply only a current clean review,
  using its reviewed fingerprint. Discard superseded Ready runs through the door when supported. Never approve them.
- Keep batches within the door's limits. Leave out records that cannot fit intact, and record each ID, its reason and
  the affected counts. On a timeout, read the run's status before retrying. Use a resumable door if ordinary batches
  exceed its budget.
- Apply one reviewed run first, undo it through the door and verify the native counts and any retained edits. Get a
  fresh review if the same upload resolves to the undone run. Confirm the reapply before applying the rest and record
  the run IDs and undo order. Use the tool's documented full restore when final adoption closes the journal's undo.
- Read back counts and records of each kind in the destination. Keep a receipt in `evidence/` with source and live
  counts and the IDs and reasons for any omissions or changes. Keep captures private. Sign out of the owner session,
  confirm it is revoked and delete temporary sign-in and session files.

## Switch

Prepare the last catch-up, exact setting, window and undo for [the company's decision](../decide/SKILL.md). When the
switch moves a name customers use (DNS, a Worker route, a custom domain), plan, rehearse, ask and apply it with
[cut-over](../cut-over/SKILL.md). Keep the observed DNS settings intact for that plan. Take a fresh restore point,
catch up, make the recorded change
and prove the customer paths signed out. Undo on failure if it cannot be resolved within the window. Keep the source
readable for the agreed period (default 30 days). Record any remaining work and its preconditions.
