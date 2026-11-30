---
name: costs
description: Watch spend and usage per tool against the cap and included usage, the agents' own tokens included, and make every new charge a question before it is spent. Use daily, before a billable resource, and when a provider warns.
---

# costs

Role: business process (the bill and the cap); each manager reports its tool's usage; strategy watches the agents' own use. The host's resource lists through a read-only grant (`workers:read`, `d1:read`, `r2:read`, `queues:read`; `check-access`, "A cloud grant"). No grant carries billing: the plan's price and the bill stay on the owner's billing page (`/subscriptions` answers `Authentication error`). Usage is readable: on Cloudflare a grant reads each D1 database's rows read and written in the last 24 hours (`wrangler d1 info --json`) and its costliest queries (`wrangler d1 insights`).

## When

In the day's manager pass and before the first deploy in an account: one read of the account's figures since 00:00Z, as one grant command. Before creating a resource that can be billed. When a provider warns, or a tool slows on a quota.

## Steps

1. **List what is paid** in `shared.md` "Bills": each plan, subscription and renewal with its monthly price and date, and the provider's included usage per kind (requests, compute, rows read and written, storage, operations), read from its pricing page with the date read.
2. **Read usage** per tool: the provider's per-resource figures where the access reaches them (D1: `rows_read_24h` and `rows_written_24h` from `d1 info`, with `created_at` for a database younger than a day); else the tools' own counters. One line per tool: today, month to date, projected month. **Then the account's sum against each daily limit**: a free plan's limits are per account per day, not per tool (Workers Free: D1 5,000,000 rows read and 100,000 rows written a day, reset 00:00 UTC). Project a young database from its age, and double it when a cron reads history: such a cost grows each day.
3. **Compare** the projection with the included usage and `rules.spendCapMonthlyUSD`. Use that grew faster than the company did is a finding for the tool's manager (a runaway cron, a retry loop, a table never pruned): name the query (`d1 insights --sort-by reads`) and the code that runs it, and send it upstream (for a seed, to its maintainers). **Projected past half a free daily limit**: two moves at once, without waiting for the limit. (a) The heaviest tool's manager picks its schedule again by `roles/manager.md`, "The tool's schedule is yours" (the plan's daily limits with headroom, the measured rows a run reads, why recorded in `tools/<job>.md`); a slower cron delays the tool's checks, so the record says what it delays. (b) Ask the owner one question: the paid plan with its price (Workers Paid, $5 a month at the time of writing). Default yes; on the new plan each manager picks its tool's schedule again.
4. **Before any billable step**, check it fits inside what is already paid; a step that adds a charge is one question with its monthly price and a default, before it is taken.
5. **Record** and log the totals.

## Example commands

```bash
W() { rer business run --grant "$G" -- sh -c 'sleep 12; exec "$@"' sh wrangler "$@"; }   # a read-only grant; each W line is one command with its own child
W d1 list --json | jq -c '.[] | {name, uuid}'
W d1 info "$DB" --json | jq -c '{name, created_at, rows_read_24h, rows_written_24h, database_size}'   # one line per database; sum them for the account
W d1 insights "$DB" --timePeriod 1d --sort-by reads --sort-direction DESC --limit 5 --json | jq -c '.[] | {totalRowsRead, numberOfTimesRun, avgRowsRead, q: (.query | gsub("\\s+";" "))[0:120]}'
rer business run --grant "$G" -- sh -c 'curl -sS -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" "https://api.cloudflare.com/client/v4/accounts/$CLOUDFLARE_ACCOUNT_ID/workers/scripts/$0/schedules"' "$WORKER"   # the Worker's cron; the token stays in the child
W r2 bucket list; W queues list
```

`W` runs each line as its own grant command behind the 12-second D1 wait, the same form as `backup-and-restore`'s (`put-it-live` step 6). It is a shell function, since a variable cannot carry the wait's quotes: define it in the same shell as the lines that use it. These are read-only listings, which the global `wrangler` serves (`take-update`, Traps, "Which wrangler"); anything that writes runs the tool's checkout's own pinned wrangler, `node_modules/.bin/wrangler`, from that checkout.

## Traps

- **"Included in the plan" has limits per kind**: a minute cron writing every result can cross on rows written while requests stay free. Project each kind.
- **A free daily limit is shared by every tool in the account, and crossing it stops them all**: past D1's free rows, every D1 call in the account fails until 00:00 UTC (`code: 7500`, "Your account has exceeded D1's free tier daily row read limit"), and every tool there answers 503 from its database layer.
- **Billing is not readable through a grant**: say so in the record rather than reporting zero. The plan as last recorded is `operations/plan.json` (`{"cloudflare": "workers-free" | "workers-paid", "since", "by"}`; absent, Workers Free): the session that learns of a change (his answer to the paid-plan question) writes it.
- **Every grant needs the owner's click**: do the daily read from the tools' own counters, and read the provider's lists when a grant is already open for other work; never ask him daily for a read.
- **Test resources cost too**: scratch databases and staging installs are listed and removed when their test ends.
- **Prices change**: re-read the pricing page monthly and date the figures.

## Done when

`shared.md` "Bills" has every paid item, usage per tool with today, month to date and the projection against the cap, and every charge not yet paid for is a question sent before it was taken.
