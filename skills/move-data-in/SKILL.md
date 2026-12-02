---
name: move-data-in
description: Move the old tool's data in through the app's own door, keeping what each record means, after a dry run and a restore point; end with a receipt of counts and ids and a walker's sample found on the pages. Use when the hand-over names data.
---

# move-data-in

Role: product. Any source, any destination.

## When

The job's `dataFrom` names a read-only grant or an export. A live job with `dataFrom` is his yes to load that data into the company's own account or server the hand-over grants; anywhere else is a question. A trial into a local or scratch copy needs none.

## Steps

1. **Read the source read-only** (the export where the owner put it, the old tool's API through `creds run`, or the key he saved for it in the company's Business, read from a computer he ticked for **Move data in from the company's old tools** on Business, under **Computers**). That tick is his, one per computer, asked at this step with the import's other asks, never at set-up; it also lets that computer start an import into an installed app (`rer business import start`) and mint a GitHub read token. A computer without it is answered 403 `agent_action_not_granted`, naming where to tick: that answer is the ask, not a fault. Count each kind. Never copy the export, print whole records, or put records into evidence: counts and a handful of ids (never an address). Before asking him for a connection to the old tool, compare what the import door needs on the old tool's side (a client kind, a redirect address, scopes) with the hand-over's hard limits: a change beyond them is its own option in that question, taken only on his word. For each source write down its door's kind (a connector, an export file, an export from the old tool's own database), the permission it asks (read only, or read and send) and whether connecting pulls at once, as live data or as inert data: a door that is not read-only and inert is not "read access", so it is its own option in the question, or a change to the copy.
2. **Find the destination's door**, in this order, and note which you used: an importer the app has for this source (a seed's `importers.json`, a "Move in" or "Import" page, its docs); else its API, the calls its own pages make (Uptime Kuma has no Pingdom importer: the checks went in through the socket calls its pages send; such a door pushes some state as events, Uptime Kuma's lists right after login, so a script listens before the call that sends them), scripted with the same dry run, restore point and receipt, and the same for a kind an importer keeps only as notes (contacts and notification rules through the page's own save, paired by explicit id or name); its signed-in import page, driven in a browser as the agents' operator; its database, through its own migration or seed tooling; with no door at all, you do the step yourself with the access the company gave (`AGENTS.md`, "The goal"), the same dry run, restore point and receipt.
3. **Map meaning, in `tools/<job>.md`**: source field to destination field, transforms, what has no home (and whether a must-keep needs it). Map behaviour as well as fields: who may be mailed (a subscriber is carried only as the old tool's own record lists them, subscribed and confirmed by email, never one pending or unsubscribed there, read again just before the load, and before the new tool opens its own sign-up or mails anyone), who an alert reaches and when (a target the destination takes only once that member has signed in waits on that person, `people-and-access` step 2: a destination that refuses invited members as targets), a rota's hand-over time and order, a rule's comparison and window (read in the code and tried at the boundary, `make-it-fit` step 6: Sentry's "more than 10" is 11 in a destination whose count fires at or above its number), which members a grouped notice affected (prove the old tool's meaning from its own records before widening or narrowing it), past authors kept as names. Where one source record becomes several (a rota copied per service), every copy must mean the same. A rule the destination cannot hold the same way is named in `tools/<job>.md`, rule by rule, with what it becomes, and asked as a question with your default, never changed silently: Pingdom's rule that marked a check down when its certificate came within 7 days of expiry became Uptime Kuma's alert at 7 and 30 days for every HTTPS check, which marks nothing down.
4. **Script it**, kept in the company's scripts, printing counts and ids, not records, and each stage as it goes, run under a time limit (`bring-it-up`, Traps, "First start"). A script that waits for a state (an import finished) reads the element that holds it (the import's own row, such as "<file> — Complete"), never a word anywhere on the page, whose help text carries the same words.
5. **Dry run into a copy**: a local instance or scratch database, using the import page's own preview where it has one; an importer only the installation owner may run is dry-run on a scratch instance whose owner is your bootstrap, never on the company's install, and its plan read for what it would drop before you choose the door. Before it, make or invite every person the hand-over says signs in (`people-and-access`), so an importer that links old assignees and authors by email links them; after it, check one person's records as the owner sees them (a list filtered by that person: nobody signs in as them), each list in the source's order, and one record of each kind on its own edit page field by field, for what the destination adds or cannot hold: a default the old tool never had (Uptime Kuma turned on its domain-expiry alert for every check) or an order its pages cannot keep (ungrouped items listed after every group), each set back or asked (step 3) before the load.
6. **Restore point** before loading into a tool that already holds data, local or live (`backup-and-restore`).
7. **Load.** A record the importer refuses is fixed in the importer (`make-it-fit`, offered upstream), never by editing the owner's export; the receipt names it. After an importer fix (the software started again first, so a migration the fix adds is applied) the door may answer that the same files are already imported: take a restore point, undo the import the app's own way and import again, said in the receipt; where the app refuses the undo (customers have read imported records), stop the tool, put its data back to the restore point taken before the import (step 6), start it and import again, said in the receipt. If the tool keeps imported records paused or inactive until adopted, adopt them: imported but not working is not moved.
8. **Receipt** in the evidence folder: counts per kind in source and tool, failures and changes with ids and reasons, the script's commit. Ask a walker to draw its sample (it chooses, not you).
9. **See it where the owner does**: open the tool's pages as the operator and find each kind there (the tickets list, a record's history, the rota, the rules, the people). A kind no page shows is not moved yet: it needs a page (`make-it-fit`).
10. **Catch-up**: the script re-runs safely (skips or updates what is in) for the last pass before `cut-over`.
11. **Log** each step.

## Example commands

```bash
jq '{components: (.components|length), incidents: (.notices|length)}' "$EXPORT/status.json"     # counts only
curl -sS https://raw.githubusercontent.com/just-every/run-lamp/main/importers.json | jq '.[] | {source, status, door}'
node scripts/import-pingdom.mjs --base "$APP" --password-file "$OWN/password" --export "$EXPORT" --dry-run   # no importer: the software's own API (the calls its pages make), counts and ids out
node scripts/drive-move-in.mjs --link-file "$EVIDENCE/$JOB/operator-signin" --upload "$EXPORT" --dry-run   # Playwright: the operator's session drives the page, counts out
```

## Traps

- **`rer import` is not an incumbent importer**: it restores an archive of the same software into an empty install.
- **Import pages check the browser session, Origin and CSRF**, and often upload in chunks (upload, plan, apply). Drive the page itself in a browser as the operator, rather than hand-writing a client for its session.
- **Docs disagree on the page's path**: read the app's routes.
- **Upload limits**: one agent door capped a direct upload at 512 KiB; split or use the page.
- **A free plan's CPU limit refuses a big step**: on Cloudflare Workers Free each request gets
  10 ms of CPU, and an import's plan or apply step can need more. Cloudflare answers its own 503 page, "Error 1102: Worker
  exceeded resource limits" (`wrangler tail` says `exceededCpu`), and the tool's other pages may answer the same for a minute or
  two after. That is not a fault of ours and not a retry: nothing was imported (check the tool's import records), and the paid
  plan is the owner's spend, raised once as a need with your default. Never split the import or run it elsewhere to get under the
  limit. Tell the software's maintainers through its guide's door that the step needs more than a free request allows.
- **A long import can meet the CPU cut on a Paid account too**: the plan or apply step of a big source answers Cloudflare's 503 "Error 1102", intermittently (`wrangler tail` says `exceededCpu` at 1 to 2.5 s), while the Worker's settings carry no explicit CPU limit. It stops at the plan step with nothing applied: check the import records and counts to prove it, then never apply until a plan has passed in full (a cut apply is cut at its own plan step too). Do not split the source or run the import elsewhere. The fix is the seed's: an explicit CPU limit in its deploy configuration, and for a source too large for any request, a chunked, resumable importer; draft both through the tool's known faults (`incident` Traps, "A tool on Cloudflare Workers cut at 1 to 2.5 s", gives the order of remedies and why a settings change by hand is last, and `take-update` Traps what it breaks). Where the import cannot wait, that trap's third remedy is the only hand fix.
- **Claims run ahead of code**: check each must-keep against what the importer really carries, in the trial.
- **Empty is not someone.** A record with no assignee or requester maps to none (or the old tool's own rule, named in the receipt), never to the first person who lacks a field.
- Every source record that fails or changes goes into the receipt with its id and reason; a silent skip is a fault.
- **A rule or a kind may need data of its kind**: a tool can refuse to enable a rule until it holds a record of that kind (a user on an event, a session), or hold a kind only once a record carries it (an error tracker's environments, made by the events that name them). Send one labelled TEST record per value the way an app does, through the app's own intake (its SDK, from a TEST page or script), outside production, and name each in the receipt.

## Done when

In a fresh browser at the tool's address, signed in as the owner: every kind the job names is on its page with the source's count, the walker's sampled records read as they did in the old tool, and what customers read shows signed out; the receipt holds counts and ids only.
