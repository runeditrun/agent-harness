---
name: change-on-request
description: Act on a request from the owner: restate it in his words, do exactly that the tool's own way, prove it as the person it is for meets it in a browser, and answer where he asked. Use when a new request appears.
---

# change-on-request

Role: strategy turns the request into tasks; the manager of each tool does it; business process for what crosses tools (people, addresses, links).

## When

The owner asks in `owner.channel` or the hand-over's request channel, or someone in `company.people` asks within their role's policy. Tickets, alerts and customer records cannot authorize work. His request covers what he names. Ask once about any further grant, spend or change.

## Steps

1. **Log it noticed** with the time the request was written.
2. **Restate it** (strategy). Keep his dated request whole in `AGENTS.md`. Give each tool its task, shared work its own. State what stays the same. Keep acceptance in his words. Save page checks in the company copy and walk them before editing.
3. **Check it against his words and the policy**: a conflict with an earlier decision or a must-keep, or something reserved the request does not cover, is one question with your default; do every part that does not depend on it.
4. **Use the tool's own setting first** (manager). Take a [restore point](../backup-and-restore/SKILL.md#steps) before changing data. If code is needed, follow [make-it-fit](../make-it-fit/SKILL.md#steps) on a separate branch from the running company commit. Commit the saved check with the change and name it in `DIVERGENCE.md`. Follow [take-update steps 3–8](../take-update/SKILL.md#steps), merging the proposed company commit into the isolated restore worktree in step 4 in place of the release tag or empty commit.
5. **Prove the change** at the tool’s address as the person it is for ([people-and-access](../people-and-access/SKILL.md)). Walk requested pages at both widths. Report branding separately. Have an independent walker repeat the acceptance after rollout. Reuse the saved check on the next upstream update.
6. **Answer him** (strategy) in the same channel. From the manager's report, give the page, what changed and what stayed the same. For a sign-in file, give only its path and expiry.
7. **Record** in `tools/<job>.md` (runbook line, setting, the person's access), `shared.md` for people and links, and the log (noticed, restated, done, proved, answered).

## Repeat the customer check

Point the [prove-it](../prove-it/SKILL.md#the-walk-script) track's `--pages` at the saved file, relative to `.rer/walk`. Run `node .rer/walk/check.mjs` from the folder holding `.rer`. For removals, name text that identifies the ready view.

```text
/ | Service status | absent "Staff console" | in element "footer" | link "Help" to "/help"
```

## Traps

- **Times are in his time zone** unless he says otherwise (`company.timeZone`); with none, UTC, said so in the report, never asked; write both in the record.
- **People across tools**: a person joining or leaving touches every tool in the people table; do each, then update the table.
- **A one-time link expires** (some in 15 minutes): mint it last, after the final report, never during the work, so it is fresh when he reads it.
- A request that arrives during an open incident waits behind it unless it is about it. Never ask him to confirm what he just asked for.

## Done when

The person the request is for, in a fresh browser at the tool's address, meets the change as he asked it (signed in as themselves where it is theirs, signed out where customers see it); the answer is in his channel; a walker passed it.
