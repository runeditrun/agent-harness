---
name: lapel
description: Optional. Have a person judge the tone of a finished email or post in this company's Lapel, then recheck that exact draft.
---

# A person's read on tone

Use this if the company has Lapel and you choose to, or the owner asks. A draft already marked for a tone read stays
held until it is clear. A draft needs two answers on the same visit: a person says in Lapel whether these words sound
right, and only that; the tool that holds the draft governs whether it may go. Approval sends nothing and lifts no hold.
Lapel's own `docs/routing.md` has the rest: who may see a draft, every state, refusals, withdrawing, outcomes.

1. **Check the promises.** For every offer, amount, date and claim in the draft, find the approval that covers exactly
   that: the tool's current claims (`stump.desk.read` `claims`) or the owner's dated decision. If there is none, ask the
   owner or leave it out. `blocking: false` is not a yes, and you never write a claim to get a draft through. Keep each
   measurement with its own conditions: 20 in 10 minutes and 30 in 12 don't make 30 in 10, even if a claim check passes it.
2. **Choose who sees it.** Start with `"sharing": "owner"`. Use `named`, with the `reviewerGrant` the owner gave you, or
   `reviewers` only where the owner cleared these drafts for them. Leave out private details, and leave the draft where it
   is if its channel or a promise to someone forbids showing it. Never widen sharing to get an answer.
3. **Ask, read, correct** with the commands below. If this company's policy makes a call wait, tell the owner on Today
   which request it is by the revision (an ask) or review ID (a read) on its page, and carry on with other work.

**One note per draft**, in the record, rewritten before each ask or edit and after each answer: the current draft's ID and
revision with its review ID; older copies and why they don't count; each promise and its approval; who holds delivery;
the files; the next step. If the tools disagree with the note, the tools are right.

## Commands

Keep these in `work/<pass id>/<draft>/`, filled in from the current hand-off, with a new request file for each ask:

```
read.json      {"action":"get","handoff_id":"HANDOFF","idempotency_key":"HANDOFF-read"}
facts.jsonl    {"name":"stump.desk.read","arguments":{"action":"paused"}}
               {"name":"stump.desk.read","arguments":{"action":"venue_rules","venue_id":"VENUE"}}
               {"name":"stump.venues.members","arguments":{"action":"eligibility","venue_id":"VENUE","person_id":"PERSON","idempotency_key":"HANDOFF-member"}}
               {"name":"stump.venues.fit","arguments":{"action":"usage","venue_id":"VENUE","at":"DUE_AT","idempotency_key":"HANDOFF-usage"}}
request-1.json {"sourceId":"a new UUID, kept for this draft","context":"Who reads it and why, in general","sharing":"owner","mediaCheck":"safe-text-reviewed"}
```

`safe-text-reviewed` is your word that you read the draft and it shows nothing private. **Ask**, with `draft` set to that
folder and `n` to the number of the request file:

```sh
set -o pipefail; umask 077
door() { python3 -I pack/skills/manage-on-schedule/door-call.py "$@"; }
door stump call stump.handoffs.manage --scopes stump:handoffs --args-file "${draft:?}/read.json" |
  node pack/skills/lapel/bridge.mjs project stump "$draft/request-${n:?}.json" "$draft/binding-$n.json" |
  door lapel call lapel.submit --scopes reviews:write --no-mail --args-file /dev/stdin
```

`Lapel source held` means nothing was submitted; the Python error under it is only the empty pipe. If the answer is lost,
run it again with the same `n`: you get the same review. `lapel.list` shows when it is decided. **Read** it then, and again
just before use. Set `read_state` only if an earlier read gave you one:

```sh
set -o pipefail; umask 077
door() { python3 -I pack/skills/manage-on-schedule/door-call.py "$@"; }
state="${read_state:+,\"requestState\":\"$read_state\"}"
door stump call stump.handoffs.manage --scopes stump:handoffs --args-file "${draft:?}/read.json" > "$draft/now.json" &&
door stump batch --scopes stump:desk,stump:venues --args-file "$draft/facts.jsonl" | tee "$draft/facts.txt" >&2 &&
door lapel rpc tools/call --scopes reviews:read --no-mail \
  --params "{\"name\":\"lapel.status\",\"arguments\":{\"id\":\"${review_id:?}\"}$state}" |
  node pack/skills/lapel/bridge.mjs check "$draft/binding-${n:?}.json" "$draft/request-$n.json" "$review_id" "$draft/now.json" "$draft/facts.txt"
```

- `rewrite`: save the reason and note with the review ID and revision **before** you edit. Edit the current draft
  (`stump.handoffs.manage` `edit` with its `expected_revision`), check its promises, and ask again: next `n`, same
  `sourceId`, sharing chosen again, `previousId` the latest review ID.
- `stale`: the draft, its place or the request changed, or the review ended. Ask again with the next `n`, as above.
- `held`: `because` says why. `tone-approved-source-unconfirmed` means the person approved. Add `--source-may-proceed` at the
  very end only if nothing is paused, the member is `eligible`, `stale_rules` and `changes` are empty, `counted` (this post
  included) fits `limit`, the account, place, time and any required disclosure are right, and no Stop or send hold stands.
- `tone-cleared` settles it for this visit. `pending`, an error or no verdict leaves the draft held.

**Stump** needs an open hand-off (`stump.handoffs.prepare` with the saved draft's `item_id`). If policy refuses that, the
draft stays held: note it and go on. If a hand-off holds its own copy of a saved draft, the hand-off is current; keep both.
**Orbit**: `door orbit call orbit.drafts.read --scopes drafts:read` with `{"id":"DRAFT"}`, `project orbit`, no facts line or
file. Check consent and earlier sends there. **Mango** gives agents no draft text, so it stays held. **Other tools**: fill in
`lapel.submit` as `docs/routing.md` shows and compare every field yourself before use.
