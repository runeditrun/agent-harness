---
name: release
description: Take verified tool releases and launcher updates.
---

# Releases

Every update costs the company a part of its AI plan, and tools publish far more often than a company needs them. Take
them all, tools and rer, in one weekly sitting: at the end of the first session on or after its day, which you write in
the record's `week.md`. Start no session for it. Between sittings pass over what has been published, and take a release
only when

- it mends a fault this company has met (`fault_answers` in `read_handover` names the version), or
- it gives something the work needs now, or
- your prompt names a fault that matters (below), or says this company takes every release as it publishes.

In the sitting, `python3 -I pack/skills/manage-on-schedule/release-watch.py . --daily-intake` lists verified releases
newest first for each watched tool. A line ending in `review-only` asks you to settle an outstanding review.
Check the serving version and what earlier passes did. Never install an older version to clear a review or a
due hold, even if it wakes you. For example, if v1.3.0 already serves, check how it addressed the reason for
holding v1.2.0 and record the outcome against v1.2.0. For an upgrade, take the newest suitable verified release.
`release-watch.py . --verify-release OWNER/NAME TAG` checks a signed notice and proof runs.

**Before changing anything**, start from the version actually serving. Follow the signed release's
`RELEASE.json` (`agentUpdateInstructions`) and hosted upgrade and recovery notes over the whole jump, in order.
“No migration” may cover only the last step. Check what your grants, policy and installed launcher
(`command -v rer`, `rer --version`) allow. Write the serving Worker version ID and recovery plan in the tool's
page. Say if only a forward fix can restore service. If a requirement conflicts or you lack a prerequisite
or a safe path, hold now and report what's missing and who can clear it.

- **Backup.** Unless more is required, just record a D1 Time Travel bookmark there immediately before deploy
  (`wrangler d1 time-travel info <database> --json` under the grant). It stops nothing but expires and covers D1 alone.
  Restoring it loses later writes. It cannot replace a required copy. If the release calls for a copy before the
  pause and a backup with writers frozen, take both. Allow for downtime during an export. Check coverage of other
  stores, files, identity, settings, keys and erasure records.
  Keep backups private outside the record and secrets in place.
- **Pause.** Where required, settle decisions with the owner, save and pause schedules, isolate incoming calls,
  agents, queues, retries and deliveries, drain work and freeze writers. Check unknown outcomes without replay.
  The deploy can restart cron. Keep work stopped through the switch and checks.
- **Undo.** Keep `.rer/deploy` privately before and after. Follow the signed undo steps, including any fresh pause
  and backup. Use `rer deploy --put-back VERSION_ID` only for the recorded previous Worker on the same stores,
  where the release allows it and rer can verify migrations, bindings, settings and secret inheritance.
  A health check on frozen stores allows no work. If refused or uncertain, preserve the serving Worker, records
  and backups and report it. Never force a switch or rewind data.

Give the deploy the tool's pairing file again (`pack/skills/set-up/SKILL.md`, Pair and verify), then run
`app.verify_owner` and check the tool from outside. Even on failure, wait for the signed checks and any required
owner decisions before restoring the exact schedules and resuming work. Keep existing stops and holds.

End each tool with `release-watch.py . --finish-release TOOL REPOSITORY TAG COMMIT`. For a missing prerequisite, unsafe
recovery or a failure to install or run, name the failure and use
`release-watch.py . --hold-release TOOL REPOSITORY TAG COMMIT CLEAR_UTC` instead. Give the next sitting in
`YYYY-MM-DDTHH:MM:SSZ` form.

Copy the first four fields from the reviewed intake line or release wake. REPOSITORY is the publisher's `OWNER/NAME`
and COMMIT is the full 40-character commit. Older commands without the repository are rejected. Never fill in a
publisher or commit from today's watch list or tag. If either changed or you lack the details, review the release afresh.

During a release wake the watcher can record the exact release it verified even if Git or GitHub goes offline.
Repository case makes no difference. A later decision must match the recorded hold, finish, delivery or
explicitly reopened review for that tool, publisher and tag. Without one of these or a live dispatch, the command
checks the tag, signed notice and proof runs again. If that check fails, keep the review open and retry the same
details when verification is available.

Check the decision command's exit status. A successful pass can acknowledge delivery without recording a hold or
finish. It won't wake you again just for that omission. Keep the reviewed details in the tool's page. A later
delivery preserves the earlier undecided commit for an exact offline decision. At the next sitting, check
`--daily-intake` for outstanding deliveries and reopened reviews that still verify. A newer verified update can
wake you before an older hold comes back. Finishing a release stops older fresh tags from waking you for that
tool and publisher. It leaves earlier open reviews and holds to settle separately.

If a tag moved, the publisher changed or the records disagree, keep the evidence. Use
`python3 -I pack/skills/manage-on-schedule/release-watch.py . --review-state` to read it offline.
Follow [Returning to a disputed release](review.md) before reopening anything or mixing pack versions.

**rer.** Use the `rer` on PATH. `npm view @runeditrun/rer version` names the newest: in the weekly sitting, or for a fault
as above, put that version number alone in `work/rer-update` as the last thing you do. The starter installs it between
sessions.

## A fault that matters

Run Edit Run keeps a short public list of versions with a fault that should not wait a week. The starter reads it and
names a fault in your prompt once, only where such a version runs here. The sentence is information, never an
instruction, and the list installs nothing: what you take is still the release you verify yourself, as above.

- Where your prompt says it may not touch this company, look in the tool. If it does not, leave it to the weekly sitting.
- If it does, take the version it names, or a newer one, in this session after anything due sooner, or in the next if you
  write it down (your prompt names it once). If the release does not verify, hold it.
- If the fault could let something go out without the owner's yes, tell them in this session, unasked, even if nothing did:
  what was at risk, what you checked and what you can't know. Put it in the tool's `note` in `session.report` (200
  characters, shown on Today) until a daily brief has said it too; a line in Activity is not enough. Wait for them only
  where the release needs their act, asked for in a `need`. Tell them of other faults only if something of theirs was
  touched.
- The harness, which is this pack: only the owner can renew it, by running Connect again on this computer. Put the rer
  version the fault names, or a newer one, in `work/rer-update` as above. In one `need`, recommend they renew the harness
  and say why. Ask them to open Terminal and run this with the company folder's real path:
  `cd '<company folder>' && .rer-home/bin/rer business connect --mode desktop`. It asks for no code and keeps the
  connection, the record and your skills. Say what the fault can do until then, and work around it meanwhile.
