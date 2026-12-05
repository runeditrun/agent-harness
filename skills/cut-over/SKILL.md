---
name: cut-over
description: Move a name the company's customers already use onto the company's new tool. Plan it from what is live, rehearse it on a disposable copy, ask the person once on Today, and act only on their yes for that exact plan, with a proved way back.
---

# cut-over

**Goal**: the address customers already use answers from the new tool, with no gap and no error. The way back is
proved before anyone is asked. **Why**: the address belongs to the company's customers. Moving it is the person's
decision, and only that decision moves it. Preparation, a rerun, a replay or another credential never does.

Use [`cutover.py`](cutover.py) for every step: plan, rehearse, ask, apply, restore. Never change a live name's DNS
record, Worker route or custom domain by hand or from your own script, in a scheduled pass or out of one. The script
refuses at each gate and writes nothing when it refuses. Its journal makes a rerun safe.

## Prepare, all without touching the name

1. **The new tool is live at its own address**, and the check you will use answers there: a path, and a word on that
   page that only the new tool has, such as its own `/health`.
2. **Plan** in the record:
   `cutover.py plan --hostname <name> --zone <zone> --worker <worker> --path /health --expect <word> --primary-domain <the
   Business's domain> --out record/cutovers/<name>/<UTC time>/plan.json` (never over an existing plan). The script reads everything at the name: every record,
   including CAA, any Worker route and any custom domain. The result is the plan's `predecessor`, with its digest.
   The plan names the steps, the way back, the edge-drain wait (default 360 s, past the 300 s proxied TTL) and the
   scoped credential’s one-way identity digest. The plan carries neither a token nor its provider id.
3. **Rehearse** on a disposable copy in the same zone: `cutover.py rehearse --plan … --label rehearsal-<n>`. The script
   copies the name's records, switches the copy the same way, checks it at the edge, puts it back, waits out the drain,
   and removes it. It records the result and the times in the plan. An unrehearsed plan cannot be asked.
4. **Ask once**: `cutover.py ask --plan …` writes the plan's Today decision to `need-<digest>.json` beside it: class
   `cutover`, request id `cutover-<first 16 hex of plan digest>`, the full sealed plan, what moves, the rehearsal's times and your default. Record and report
   it exactly as [decide](../decide/SKILL.md) asks every Today decision (`answers.py … asked`, then `session.report
   --need @<file>`), so the daily limit and the company's held classes apply. Keep `plan.json`, its need and its
   journals in the record, never edited: any edit makes a different plan, and that needs a new card.

## The move, on their yes

When `answers.py … pending` lists the card's `yes`, run `cutover.py apply --plan …` (the plan whose `status` shows that
request id), then record it with `answers.py … acted cutover <request id> yes "<what moved and how to put it back>"`.
For `always` or `covered`, move nothing and follow decide's cutover exception. Use the
credential used to make the plan. With a Business that is the scoped token the owner minted for the cutover, in a 0600 file,
read into `CLOUDFLARE_API_TOKEN` for the one command. Standing grants cannot change an existing name.

The script applies only when every one of these holds:

- The Business's own `read_handover` answer for that request id is exactly `yes`. Always, covered, no, or no answer
  never moves a name.
- The answer is on this computer's Business, the name is under its domain, and the Business is not stopped.
- The answer identifies its signer and carries the exact full plan digest computed by the Business. A Business without
  this report and answer contract must wait for the Platform door.
- The yes is newer than the plan's `answer_valid_hours` (default 24).
- Rehearsal, apply (including resume) and restore verify the scoped credential and zone against the sealed binding.
- What is live at the name still has the plan's predecessor digest. A changed name means observe again, plan again
  and ask again.
- The plan has never been applied or put back. A used plan never runs again.

The route method creates the Worker route on the name first. Cloudflare serves a route even while the record is
DNS-only, so the script previews the new tool at the edge before any visitor moves. Then it proxies the name's address
records and checks again. CAA and every other record are never written.

An interrupted run is resumed by running `apply` again. Each step reads the live state first, so nothing is repeated
or skipped. If the resumed `apply` refuses (the yes has aged out, for example), run `restore`: the way back needs no
new yes. A failed check puts the name back by itself.

## The way back

`cutover.py restore --plan …` un-proxies with the original TTL, waits out the drain so no resolver still holding the
edge's answer meets an error, then removes the route. It reads the name back and compares it to the predecessor
digest. It is safe to repeat. Keep the old tool readable for the agreed period (default 30 days).

## Done when

The customer's path at the name is proved signed out after the move. The plan, the rehearsal, the card id, the answer
and its time, and the journal are all in the record. The report says what moved, when, under whose yes and how to put
it back.
