---
name: cut-over
description: Switch customers from the old tool to the new one on the owner's yes, with a last catch-up, a restore point and an undo, then walk the live name as owner and as customer. Use when a tool passes on staging names.
---

# cut-over

Role: product, with business process for DNS and mail.

## When

The new tool passes a walker's walkthrough on its staging name, its receipt matches, and its links are proved (a test event sent from the sending tool's page shows on the receiving tool's page). The switch is always the owner's: nothing customers see changes before his yes.

## Steps

1. **Write the switch** as one decision. With a Business, report the decision and default as `check-access` describes. Otherwise ask in `owner.channel`. Record what customers will see change and when, the steps (DNS record, MX, widget snippet, webhook targets), the undo (old values from `shared.md`, how long it takes), how long the old tool stays readable (default 30 days, read-only), the options (switch now, at a time he picks, wait) and your default.
2. **While waiting**, keep the catch-up script ready and the staging walkthrough green; do nothing customers would see.
3. **On his yes**, the route for the live key is added for this task; confirm with `creds list`.
4. **Last catch-up**: re-run `move-data-in`'s script for records since the trial, after a restore point; receipt with the new counts.
5. **Switch**: change the record or setting; nothing else in the same step.
6. **Watch** for the time the question named: TLS, health and version, a test event through each link, mail with DKIM passing; a walker walks the live name.
7. **On a failure** you cannot fix in one round: undo with the recorded values, tell the owner what happened and what you will do.
8. **Record** in `tools/<job>.md`: switched at, the old tool's state and readable-until, the undo. Ask for the live route to be removed. **Log** each step.

## Traps

- Never switch on a yes for something else, or on an earlier yes given before the data moved.
- DNS caches: lower the record's TTL a day ahead where you can; watch from a public resolver.
- The old tool stays live and untouched; turning it off is a separate decision of the owner's.
- One change per step, so the undo is one step.

## Done when

At the name customers use, in a fresh browser: signed out, customers meet the new tool with the company's name; signed in through the owner's way in, he finds the caught-up records; a test event through each link arrives; the old tool is still readable; the undo is written down.
