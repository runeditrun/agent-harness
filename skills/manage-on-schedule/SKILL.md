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
`release-watch.py . --finish-release TOOL TAG COMMIT`, or `--hold-release TOOL TAG COMMIT <UTC>` to look again later.

**Before you end**, write the day's account to `passes/<pass id>.account.json`:
`{"items": [{"kind": "did|outcome|decision", "words": "<one plain sentence, no ids or links>", "evidence": "<record path>"}]}`.
