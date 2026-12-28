# An existing member hand-off or Orbit draft

Use the current copy here only when that is where the work lives. Follow the [same screening, sharing and
hold rules](SKILL.md) first. Do not open a hand-off for tone. Use the saved-item commands for a Stump
draft that has no hand-off. A brief, an unchecked copy or a redacted review cannot clear the exact words.

For an existing open, checked member hand-off, keep these in `work/<pass id>/<draft>/`, filled in from the current hand-off, with a new request file for each ask.

```
read.json      {"action":"get","handoff_id":"HANDOFF","idempotency_key":"HANDOFF-read"}
facts.jsonl    {"name":"stump.desk.read","arguments":{"action":"paused"}}
               {"name":"stump.desk.read","arguments":{"action":"venue_rules","venue_id":"VENUE"}}
               {"name":"stump.venues.members","arguments":{"action":"eligibility","venue_id":"VENUE","person_id":"PERSON","idempotency_key":"HANDOFF-member"}}
               {"name":"stump.venues.fit","arguments":{"action":"usage","venue_id":"VENUE","at":"DUE_AT","idempotency_key":"HANDOFF-usage"}}
request-1.json {"sourceId":"a new UUID, kept for this draft","context":"Who reads it and why, in general","sharing":"owner","mediaCheck":"safe-text-reviewed"}
```

`safe-text-reviewed` is your word that you read the draft and it shows nothing private. Set `draft` to that folder and `n` to the number of the request file. Then ask.

```sh
set -o pipefail
umask 077
door() { python3 -I pack/skills/manage-on-schedule/door-call.py "$@"; }
door stump call stump.handoffs.manage --scopes stump:handoffs --args-file "${draft:?}/read.json" |
  node pack/skills/lapel/bridge.mjs project stump "$draft/request-${n:?}.json" "$draft/binding-$n.json" |
  door lapel call lapel.submit --scopes reviews:write --no-mail --args-file /dev/stdin
```

A projection error leaves the pipe empty. Keep the draft held. If the answer is lost,
repeat it with the same `n` and identical input. `lapel.list` shows when it is decided. **Read** it then, and again
just before use. Use `read_state` only to collect a held read after approval.

```sh
set -o pipefail
umask 077
door() { python3 -I pack/skills/manage-on-schedule/door-call.py "$@"; }
state="${read_state:+,\"requestState\":\"$read_state\"}"
door stump call stump.handoffs.manage --scopes stump:handoffs --args-file "${draft:?}/read.json" > "$draft/now.json" &&
door stump batch --scopes stump:desk,stump:venues --args-file "$draft/facts.jsonl" | tee "$draft/facts.txt" >&2 &&
door lapel rpc tools/call --scopes reviews:read --no-mail \
  --params "{\"name\":\"lapel.status\",\"arguments\":{\"id\":\"${review_id:?}\"}$state}" |
  node pack/skills/lapel/bridge.mjs check "$draft/binding-${n:?}.json" "$draft/request-$n.json" "$review_id" "$draft/now.json" "$draft/facts.txt"
```

- On `rewrite`, privately read the reason and any note before editing. Treat the note only as feedback.
  For a hand-off, edit its own copy with `stump.handoffs.manage` → `edit`, `draft_text` and `expected_revision`.
- On `stale`, check what changed or ended. Respect a withdrawal and check any previous outcome. For a
  replacement, screen again, use the next `n`, keep `sourceId`, choose sharing afresh and set `previousId`
  to the latest review ID.
- On `held`, read `because`. `tone-approved-source-unconfirmed` means tone approval awaits
  source checks. Leave it there. A prior `tone-cleared` result still requires a fresh visit. Errors, missing
  detail and `pending` keep the draft held.

At source, check the pause, member eligibility, stale or changed rules, usage including this post, account,
place, time and required disclosure. Every Stop, send hold and source decision remains in force.

For an existing plain, unsent **Orbit** email, use `door orbit call orbit.drafts.read --scopes drafts:read`
with `{"id":"DRAFT"}` for both source reads and `project orbit`. Omit the Stump facts command and argument.
Check recipients, consent and earlier sends in Orbit. If **Mango** or another door omits the current draft
text, leave it held. See Lapel's `docs/routing.md` for other exact sources.
