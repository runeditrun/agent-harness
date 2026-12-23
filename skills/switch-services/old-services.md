# Reading the history of common old services

What each provider's own documentation said on 23 December 2026. Open the link when something does not fit: limits and
plans change. All of these are reads. Use the narrowest key the provider offers, since several of these APIs give the
same key the power to write.

Everywhere: follow the pages to the end, note the first and last date you really got, and write down each record's
zone.

## Zendesk (support)

- **History:**
  [`GET /api/v2/incremental/tickets/cursor`](https://developer.zendesk.com/api-reference/ticketing/ticket-management/incremental_exports/)
  gives tickets changed since `start_time` (Unix). Then
  [`/tickets/{id}/comments`](https://developer.zendesk.com/api-reference/ticketing/tickets/ticket_comments/) for the
  words (`public` false is an internal note) or
  [`/tickets/{id}/audits`](https://developer.zendesk.com/api-reference/ticketing/tickets/ticket_audits/) for every
  change and notification and whether a rule or a person made it (`via`).
- **Limits:** the incremental exports are for admins only: 10 requests a minute, 1,000 tickets a page, nothing from
  the last minute. Comments and audits: 100 a page.
- **Not there:** the export goes by when a ticket was updated, not created, so filter by `created_at` yourself. The
  list of all audits leaves out archived tickets; read theirs one ticket at a time. Mail held as spam is no ticket: it
  is in [suspended tickets](https://developer.zendesk.com/api-reference/ticketing/tickets/suspended_tickets/) for 14
  days, then deleted.

## Pingdom (monitoring)

- **History:** in the [API 3.1](https://docs.pingdom.com/api/), `GET /summary.outage/{checkid}` gives a check's `up`,
  `down` and `unknown` intervals; `GET /actions` gives the alerts, with who, by what means and whether delivered;
  `GET /results/{checkid}` the raw tests.
- **Limits:** times are Unix. Without `from`, `summary.outage` gives one week and `results` one day. `results` gives
  1,000 at a time up to offset 43,200, so walk it in short periods. `actions` gives 100 unless you ask for more. The
  request allowance left is in the `Req-Limit-Short` and `Req-Limit-Long` headers.
- **Not there:** an interval does not say why. `unknown` is not `up`. A check's settings are today's, not those of the
  day, and `GET /maintenance` says when alerts were off on purpose.

## CloudWatch alarms (monitoring)

- **History:**
  [`DescribeAlarmHistory`](https://docs.aws.amazon.com/AmazonCloudWatch/latest/APIReference/API_DescribeAlarmHistory.html):
  `StateUpdate` for changes of state, `Action` for what was notified. Deleted alarms are included.
- **Limits:** [30 days](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch_Alarms.html), 100
  records a page, one region at a time. Without `AlarmTypes` you get metric alarms only, not composite or log alarms.
- **Not there:** whether anyone received the notification: CloudWatch does not check that an action's target exists.
  For days before the 30, work from the metric itself, which [gets coarser with
  age](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/cloudwatch_concepts.html): 1-minute points for
  15 days, 5-minute for 63, hourly for 455. A short breach is averaged away in the older ones.

## PagerDuty (paging)

- **History:** [`GET /incidents`](https://docs.pagerduty.com/developer/api/reference/rest/incidents/list-incidents)
  for what happened;
  [`/incidents/{id}/log_entries`](https://docs.pagerduty.com/developer/api/reference/rest/incidents/list-incident-log-entries)
  for who was assigned, escalated to and acknowledged, and when;
  [`/notifications`](https://docs.pagerduty.com/developer/api/reference/rest/notifications/list-notifications) for
  each call, text, email or push and whom it went to;
  [`/oncalls`](https://docs.pagerduty.com/developer/api/reference/rest/on-calls/list-on-calls) for who was on call at
  the time.
- **Limits:** `/incidents` covers 1 month unless given dates, and at most 6 months at a time; `/notifications` needs
  both dates, less than 3 months apart. 100 incidents a page.
- **Zones:** where you leave out `time_zone`, `/incidents` reads `since` and `until` in the account's zone but shows
  times in UTC, while log entries, notifications and on-calls are shown in the account's zone. Pass `time_zone=UTC` on
  every call.
- **Not there:** a notification says it was started, not that the person saw it; the acknowledgement says that. A
  resolved incident has nobody assigned, so filtering by user leaves it out.

## Sorry (status page)

- **History:** [`GET /v1/pages/{page}/notices?include=updates`](https://docs.sorryapp.com/v1/notices) for incidents
  and maintenance with their times, and [`/subscribers?include=components`](https://docs.sorryapp.com/v1/subscribers)
  for who is told, by which means and about which parts.
- **Limits:** [10 requests a second](https://docs.sorryapp.com/); 500 subscribers a page. Notices can be [filtered by
  date](https://docs.sorryapp.com/v1/filtering).
- **Not there:** the documentation shows no record of who received which notice, or of people who unsubscribed. It
  says Slack, Teams and Google Chat subscribers have to authorise themselves, so plan for them to join the new page
  again. Writing a notice there publishes it to everyone.

## Statuspage (status page)

- **History:** [`GET /v1/pages/{page}/incidents`](https://developer.statuspage.io/#operation/getPagesPageIdIncidents),
  each with its `incident_updates` (`display_at` is when it is said to have happened, `created_at` when it was
  written, `deliver_notifications` whether subscribers were to be told), and
  [`/subscribers`](https://developer.statuspage.io/#operation/getPagesPageIdSubscribers).
- **Limits:** 1 request a second; 100 a page.
- **Not there:** `/subscribers` shows only `active` ones unless you pass `state=all`: unconfirmed people and those
  quarantined after a failed delivery are left out. People who unsubscribed have their own list,
  `/subscribers/unsubscribed`. No record of who received which update.

## Sentry (errors)

- **History:**
  [`GET /api/0/organizations/{org}/issues/`](https://docs.sentry.io/api/events/list-an-organizations-issues/) with
  `query=` left empty, since the default shows unresolved issues only; then
  [`/issues/{id}/events/`](https://docs.sentry.io/api/events/list-an-issues-events/).
- **Limits:** 100 a page. Errors are [kept 30 days on the Developer plan and 90 on the
  others](https://docs.sentry.io/security-legal-pii/security/data-retention-periods/).
- **Not there:** the issue list does not say whom an alert reached. `firstSeen` can be older than the oldest event you
  can still read. Two tools group the same errors differently, so compare what a person was told about, not the number
  of issues.
