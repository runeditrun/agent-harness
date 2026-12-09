---
name: manage-on-schedule
description: A scheduled pass over the company's tools - what the starter wakes, how releases roll, and what a pass leaves behind.
---

# manage-on-schedule

The company's starter wakes one pass at a time. A guard checks each command; when it refuses, its words say what to do.
Reports are `started` or `working`, and a pass asks at most three Today decisions a day, each as `--need @<file>`.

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

**Before you end**, write the day's account to `passes/<pass id>.account.json`:
`{"items": [{"kind": "did|outcome|decision", "words": "<one plain sentence, no ids or links>", "evidence": "<record path>"}]}`.
