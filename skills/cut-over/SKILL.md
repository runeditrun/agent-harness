---
name: cut-over
description: Switch customers from the old tool to the new one, with a last catch-up, a restore point and an undo, then walk the live name as owner and as customer. Use when a tool passes on staging names.
---

# cut-over

Role: product, with business process for DNS and mail.

## When

The new tool passes a walker's walkthrough on its staging name, its receipt matches, its links are proved (a test event sent from the sending tool's page shows on the receiving tool's page), and the company's set-up leaves this switch to you: read the hand-over's `rules` (`ownerOnly`) and the record's `AGENTS.md` first. Where either keeps this tool's cut-over, or its address, mail or subscribers, for the owner, no step below runs until his dated go is in the record.

## Steps

1. **Plan the switch.** Record the change customers will see, switch time, DNS, MX, widget or webhook changes, old values for undo and how long the old tool stays readable (default 30 days).
2. **Prepare** the catch-up script and verify staging.
3. **Check access** for the switch and its undo with `creds list`.
4. **Last catch-up**: re-run `move-data-in`'s script for records since the trial, after a restore point; receipt with the new counts.
5. **Switch**: read the record again (When); if customers use the old tool today, report the owner's switch as a `cutover` need (`check-access`) and verify it once done. Otherwise change just the recorded setting.
6. **Watch** through the recorded watch period: TLS, health and version, a test event through each link, mail with DKIM passing; a walker walks the live name.
7. **On a failure** you cannot fix in one round: undo with the recorded values, tell the owner what happened and what you will do.
8. **Record** in `tools/<job>.md`: switched at, the old tool's state and readable-until, the undo. **Log** each step.

## Traps

- DNS caches: lower the record's TTL a day ahead where you can; watch from a public resolver.
- The old tool stays live and untouched.
- One change per step, so the undo is one step.

## Done when

At the name customers use, in a fresh browser: signed out, customers meet the new tool with the company's name; signed in through the owner's way in, he finds the caught-up records; a test event through each link arrives; the old tool is still readable; the undo is written down.
