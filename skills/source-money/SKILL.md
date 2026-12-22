---
name: source-money
description: See what each ad, channel or campaign has cost and brought in to date, and what is unknown, before spending more.
---

# What each source cost and brought in

Optional, for when you are deciding whether to spend on a source again. A weekly report hides a source that has cost
money since the start and brought nothing. This puts one line per source, from its first day to now, in front of you.
What to do about it is yours.

Keep the readings in the record, for example `sources.csv`, one row per total you read, over the days it covers (`to`
is the day after the last one). Then `python3 -I pack/skills/source-money/source-money.py <record>/sources.csv`:

```csv
source,measure,from,to,value,currency,read
ads-winter,spend,2026-12-01,2026-12-22,240.00,USD,trivet.campaign.read 22 Dec
ads-winter,visits,2026-12-01,2026-12-22,130,,vane.stats.query utm_campaign 22 Dec
ads-winter,inquiries,2026-12-01,2026-12-22,3,,form records carrying the tag 22 Dec
ads-winter,customers,2026-12-01,2026-12-22,1,,nectar paid_starts bySource 22 Dec
ads-winter,money_in,2026-12-01,2026-12-22,180.00,USD,nectar confirmed_collections bySource 22 Dec (complete)
ads-local,spend,2026-12-15,2026-12-22,150.00,USD,ad invoice 0042
ads-local,customers,2026-12-15,2026-12-22,0,,nectar paid_starts bySource 22 Dec (complete)
```

It prints each source's spend, visits, inquiries, signups, customers, money in, refunds, known costs and what is left.
A measure with no row, or `unknown`, prints `unknown`; days not covered are listed. Re-reading a total replaces its row
(git keeps the old one); overlapping rows are refused, because they count twice.

## Where the figures are

One tag ties them: the exact `utm_campaign` on the landing link. Use a different one for each thing you pay for.

| Column | Read | What it leaves out |
|---|---|---|
| spend | Trivet `trivet.campaign.read` with `from` and `to`: rows by `source` and `campaign`. With `account` and `month`: Google Ads by campaign ID, so note which tag each ID carries | campaigns Trivet did not create; otherwise the ad account's own report or invoice |
| visits | Vane `vane.stats.query`, `dimension: "utm_campaign"` | visitors who declined, and untagged links |
| signups | the same call with a `goal`, by UTC day | goals not set up |
| inquiries | an Orbit form with a hidden field that takes `utm_campaign`, or Trowel `trowel.campaign.results` for a page only that ad links to | a HappyToHelp ticket has a channel, not a source |
| customers | Nectar `nectar.billing.summary`, `paid_starts`: `bySource`, by the tag on the join link. Mark the site's join links `data-vane-join` so the visit's tag reaches it | accounts that did not come through a join link |
| money in, refunds | Nectar `nectar.billing.summary`, `confirmed_collections`: `bySource` (below). Or Vane `purchase_value` by `utm_campaign`, where the checkout reports its orders and refunds | money from accounts with no join link; the Business's numbers have no source at all |
| costs | your own record: job days, contractors, fees | no tool reads them |

## Reading it

- **Exposure, not cause.** A tag says which link someone came by, not why they bought or whether they would have
  anyway. Each count is of recorded tags: someone the source sent whose tag was lost is under unattributed.
- **Unknown is not zero.** Write 0 only when a read covers those days and says so. A `partial` figure goes in with a
  `~` (`180.00~`), and its `reasons` say what is missing. `no_source` and a failed or missing read are `unknown`.
- **No result yet** is spend with a read 0 beside it. How long buyers here usually take is what tells young from failed;
  if no source has shown that yet, it is unknown too.
- **A late payment** belongs to the source the customer came by, on the day the money arrived: re-read money in from
  the source's first day. **A refund** goes under `refunds`; the customer still counts.
- **Unattributed** is a source of its own. Put there what a tool's total leaves over after the sources, or the whole
  total when it has no split (then each source's own figure is `unknown`), never shared out among them. If it is large,
  the other lines say less.
- Read every measure to the same day where you can. Currencies are never added together.

## Nectar's money by source

`confirmed_collections` gives `bySource` from Nectar 0.1.32: per currency, one row per `source`, `medium` and
`campaign` on the link the paying account joined through, with `grossCents`, `refundedCents` and `netCents`.

- **Older Nectar, or no total.** An answer with no `bySource` key comes from an older Nectar: each source's money is
  `unknown`, not 0, and the whole total goes under unattributed. `bySource: null` (no `amounts`) is `unknown` too.
- **Cents, per currency.** `grossCents` is money in and `refundedCents` refunds: 18000 is 180.00. One CSV row per
  currency; currencies are never added together. Processor fees are not taken off; they are a cost.
- **Exact tags.** `Google` and `google` are two rows. Add every row with the same `campaign` into that tag's line, and
  spell links the same from now on. Nectar keeps `utm_campaign` only on a link that also has `utm_source`.
- **Unattributed** is every row with `source: null`, up to three per currency, added into one line. `via` says why:
  `join_link` the link had no tag, `other` no join link, `source_removed` the account's source record is gone.
- **A source can read lower later.** When a customer is erased, or the store is restored from an export, its money moves
  from its source to `source_removed`; nothing was refunded and the totals do not move. Take every line from the same
  read, or that money counts twice.
- **Long lists.** At most 100 rows per currency. When `bySourceComplete` is false, `bySourceRest` totals the rest (not
  unattributed) and a tag not listed is `unknown`: read a shorter window. When it is true, a tag with no row read 0.
- **Cash, not the books.** It counts payments and cash refunds as they happen. Where Nectar withholds a month's reports,
  journals, CSVs or signed monthly reads for Finance, that hold stands; this read does not stand in for them.
