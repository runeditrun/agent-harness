---
name: manage-on-schedule
description: A scheduled pass over the company's tools - what the starter wakes, the company's work, how releases roll, and what a pass leaves behind.
---

# manage-on-schedule

The company's starter wakes one pass at a time. A guard checks each command; when it refuses, its words say what to do.
Reports are `started` or `working`, and a pass asks at most three Today decisions a day, each as `--need @<file>`.
Each pass reports every tool as it is now at least once in `tools`, with the reported address, version, last check,
`sign_in_path` and `sign_in_door` (`skills/set-up`). Use `note` only for what the owner can now do with that tool.
A row replaces his last one at that address, so a step that is not his (`AGENTS.md`) leaves Today.
An ask stays on his Today until he answers it (`decision_answers`) or you take it back, so keep each ask you open in the
record. Each pass, read those he has not answered against "The owner's alone" (`AGENTS.md`): one you would not make now is
withdrawn with `--withdraw '[{"class":"<class>","request_id":"<id>"}]'` (`[{"action":"<button words>"}]` for any other ask).

**Manager intake.** At the start of every manager pass, read the record's `manager-jobs.md` in full if present. Read it
on its own. If the reader limits output, continue in order through the end. Use the latest entries of `manager-daily.md`
for context and search older entries or the relevant tool notes for a job's prior outcome. Keep the intake as filed.

Each job stays open until its outcome is recorded. Take up every open job in this pass, even when something else woke
you. Check prior receipts or current state before repeating an action. Before ending, record each open job's disposition
under this pass in `manager-daily.md`, keyed by the filing timestamp and job title or ID. Record what you did and verified
(or point to the existing receipt), or what it waits for and who or what can clear the wait. Revisit waiting jobs when
their conditions change.

**The company's work.** Whatever woke it, a pass also does the company's work (`roles/company-manager.md`) while
today's is not in the record: each running tool's agent door, the week's work its seat names.

**Releases.** The starter delivers a tool's release once its signed notice verifies; check one yourself with
`python3 -I pack/skills/manage-on-schedule/release-watch.py . --verify-release OWNER/NAME TAG`. Before a deploy, write
`Manager restore point <pass id>: <running version>; <restore point>; <undo>` in the tool's runbook and start the deploy
with `MANAGER_ROLL=<tool id>`. A deploy past ten minutes runs through `long-run.py start` and `wait`. End with
`release-watch.py . --finish-release TOOL TAG COMMIT`, or hold it. A hold names in the record the evidence that clears
it and who or what produces it. Evidence the company can produce (a second agent of its own reading the exact signed
commit, a scratch install under its own grant, a put-back run) starts in this pass, which then finishes the release or
holds it with what the evidence showed. `--hold-release TOOL TAG COMMIT <UTC>` sets a recheck for what is outside the
company's reach (a publisher's answer, a running build), never a way to wait. The owner's go is for a tool's switch and
what his policy in the Business names, not for each update of a tool running beside the old one.

**rer.** The company has one copy, `sandbox/rer`: the `rer` on your PATH. This computer runs it outside your pass, so
you cannot write it. To move to a newer release, write only its version to `work/rer-update` (`echo 1.2.3 > work/rer-update`)
and end the pass: the starter installs that release from npm between passes and wakes one when it has moved. If it did not
move, `work/rer-update.result` says why. Never install a second copy.

**Before you end**, write the day's account to `passes/<pass id>.account.json`:
`{"items": [{"kind": "did|outcome|decision", "words": "<one plain sentence about what the owner can do now>"}]}`.
When today's work leaves something the owner can use or decide, put that in the account and keep waits and evidence in the record.
