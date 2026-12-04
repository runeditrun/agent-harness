---
name: move-in
description: Move a company in from its old tool (records, people, rules, subscribers) keeping what each record means, with a dry run, a restore point and a receipt; then prepare and make the switch customers see, with an undo.
---

# move-in

**Goal**: everything the company had in the old tool is in the new one, meaning the same, and the switch is ready to
make in minutes. **Why**: a company expects its history and people to come with it, and no subscriber to be asked again.

## Read, then find the door

- Read the old tool read-only: the company's export, a read-only key, or the Business's import connection. Getting that
  access may need the person's sign-in or consent at the old vendor; that click is theirs, all around it is yours.
- The door in, in this order: the tool's own importer (`rer business import start <app>`; a seed lists its importers in
  `importers.json`, and `rer business next` names its Move in step); else the API its own pages call; else its import
  page driven in a browser as the operator; else the step done yourself. `rer import` restores an archive of the same
  software; it does not import from another tool.

## Keep the meaning

- **Subscribers and contacts** arrive as the old tool had them: subscribed stays subscribed, nothing asked of them.
  Carry only people the old tool lists as subscribed and confirmed, never one pending or unsubscribed there; read the
  list again just before the load.
- **Rules**: read each comparison in the code (one tool fires on `>`, another on `>=`) and try the boundary. A rule the
  new tool cannot hold the same way is written down with what it became.
- **People**: an empty assignee is nobody; pair records by explicit id, never order; past authors stay as names. Who an
  alert reaches, and when, comes across as it was.

## Load

- Dry run into a scratch copy and read one record of each kind on its page there; a restore point before loading into
  a tool that holds data. A refused record is fixed in the importer, never by editing the export.
- **A big import on Workers can be cut for CPU** ("Error 1102", `exceededCpu`), on a paid plan too: check the import's
  records before retrying, never apply until a plan has passed in full, and fix it in the seed (an explicit CPU limit
  in its deploy configuration, or a resumable importer).
- **Receipt** in `evidence/`: counts per kind in source and tool, each refused or changed record by id and reason (a
  silent skip is a fault). Find each kind on the tool's pages; a kind no page shows is not moved yet. The load runs
  again safely, for the catch-up.

## The switch

Moving a name, widget or webhook customers use today is a decision by risk (`skills/decide`): bring it ready, with the
time, the catch-up, the undo and how long the old tool stays readable (default 30 days). Once answered: lower the DNS
TTL ahead where you can; run the last catch-up after a restore point; change only the recorded setting; watch from
outside (a public resolver, TLS, health, a test event through each link, mail); undo with the recorded values on a
failure you cannot fix in one round, and say what happened. The old tool stays live and untouched.

## Done when

Signed in as the owner, every kind the old tool held is on the new tool's pages with the source's count; what customers
read shows signed out; the receipt holds counts and ids only; the switch is made and watched, or waits as one decision
with everything ready.
