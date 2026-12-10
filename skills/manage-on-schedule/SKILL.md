---
name: manage-on-schedule
description: A scheduled pass over the company's tools - what the starter wakes, the company's work, how releases roll, and what a pass leaves behind.
---

# manage-on-schedule

The company's starter wakes one pass at a time. A guard checks each command; when it refuses, its words say what to do.
Reports are `started` or `working`, and a pass asks at most three Today decisions a day, each as `--need @<file>`.
Each pass reports every tool as it is now at least once (`tools`): at the address set-up reported it, with its version,
last check, `sign_in_path` and `sign_in_door` (`skills/set-up`). A row replaces his last one at that address, so a step
that is not his (`AGENTS.md`) leaves Today.
An ask stays on his Today until he answers it (`decision_answers`) or you take it back, so keep each ask you open in the
record. Each pass, read those he has not answered against "The owner's alone" (`AGENTS.md`): one you would not make now is
withdrawn with `--withdraw '[{"class":"<class>","request_id":"<id>"}]'` (`[{"action":"<button words>"}]` for any other ask).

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
`{"items": [{"kind": "did|outcome|decision", "words": "<one plain sentence, no ids or links>", "evidence": "<record path>"}]}`.
Until today's company work is in the record, one item says what it left in each tool and where that waits, or what
blocks it.
