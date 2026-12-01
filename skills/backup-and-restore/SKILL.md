---
name: backup-and-restore
description: Keep each tool's data recoverable: a restore point before every change to loaded data, scheduled backups inside the company's accounts, a monthly restore test, a real restore. Use before changes, daily, monthly, and when data is damaged.
---

# backup-and-restore

Role: manager of the tool (and the product agent during set-up). The host through the Business's standing access (`check-access`, "A cloud grant"): `d1:write` for a database's bookmark, export or restore, `r2:write` to keep a copy in the company's bucket; each command gets its own child of at most 15 minutes. Backups stay inside the company's own accounts: a copy anywhere else is "where data lives", the owner's decision. Never in evidence or the record.

## When

Before any import, migration, bulk edit, restore or update of loaded data, local or live (a restore point). Daily from `watch` (the backup is fresh). Monthly (a restore proved). When data is lost or wrong (a real restore, usually inside `incident`).

## Steps

1. **Know the stores**: every place the tool keeps data (databases, buckets, queues, key-value stores, local files) with name and id, from `tools/<job>.md` and the provider's list. A store the record does not name is a finding: add it.
2. **Restore point before a change**: locally, the tool's export or a copy of its database file in the work folder; live, the provider's bookmark (D1 Time Travel, a snapshot); on a live D1 database the bookmark alone, and an export only where a copy must leave the account (Traps). Its id or path and time go in `tools/<job>.md` and the log before the change starts. Prefer a restore point that needs no stop (the database's own online backup, the provider's bookmark). One that needs the tool stopped: stop it, copy, start it again; never try, while it is down, an export known to fail on this install. A newer exporter than the copy's pin runs from its own package in your work folder (example below: for rer, its `bin/rer.mjs` runs its own verbs, where the checkout's `rer` hands them to the pin); never change the copy's pin or lock for a backup. An export that needs the owner's fresh second factor (or another proof only he holds), or fails without a cause, is a gap: log the refusal, or the exporter's version, step reached and message; draft it upstream; take the stopped-state copy.
3. **Scheduled backup**: where point-in-time restore does not cover the window the company needs, a daily export into a bucket in the company's account, named by date, pruned to the window. Each live export runs through the standing access, on the manager's schedule, with no ask; record each one. Prefer the tool's own export (it carries files and settings as well as tables). A local tool whose export fails: a fresh stopped-state copy after a disk check (`df -k`), proved equal to the stopped state with `diff -rq`.
4. **Monthly restore test**: restore the latest backup into a new scratch store, point a scratch copy of the tool at it, compare counts per kind with live and open a few records in a browser on the scratch copy, then delete the scratch store you made (in a cloud account: under one grant, each step its own command). Record the minutes it took. A local tool: a scratch worktree of the running commit, with its own runner folders, setup (its own key) and ports; copy the restore point into its state, start it, sign in with the proof sign-in (`prove-it`; for rer, `rer dev --as owner` into a 0600 file), walk the must-keep pages, compare counts, then stop it and delete the worktree, state, keys and link.
5. **Real restore**: find the last good time; count what a restore to it would discard; restore; re-apply what can be (a catch-up import); prove counts and samples on the tool's pages.
6. **Runtime state clean-up**, for state a runtime keeps beside the tool's data (a trace store, a cache) past the bound `tools/<job>.md` names: turn its writer off where nothing reads it, by a setting outside the copy (the start block or the company's tools environment); then: stop, restore point of the tool's data, move the runtime folder aside on the same disk, start, prove by the walk, and delete it once nothing holds it open: `perl -e 'alarm 30; exec @ARGV' lsof -nP +D <folder> 2>/dev/null` prints nothing (exit 142: the limit stopped it, so read again the same way; never with `-b`, which skips the reads `+D` needs and finds nothing). Until then the undo is moving it back with the tool stopped.
7. **Record** each restore point, backup and test in `tools/<job>.md` "Backup and restore", and in `incidents/` for a real restore.

Ask the owner only for a restore that would discard records people made after the restore point (with the count and kind), a copy outside the company's accounts, or a backup that costs beyond the cap.

## Example commands

```bash
W() { rer business run --grant "$G" -- sh -c 'sleep 12; exec "$@"' sh node_modules/.bin/wrangler "$@"; }   # in the tool's checkout; each W line is one command with its own child
W d1 time-travel info "$DB" --json                        # the current bookmark: the restore point
W d1 time-travel restore "$DB" --bookmark "$BOOKMARK"     # a real restore: everything after it is discarded
W d1 export "$DB" --remote --output "$SCRATCH/$DB-$(date -u +%F).sql"
W r2 object put "$BUCKET/backups/$DB-$(date -u +%F).sql" --file "$SCRATCH/$DB-$(date -u +%F).sql" --remote
W d1 create "$DB-restore-test" && W d1 execute "$DB-restore-test" --remote --file "$SCRATCH/$DB-$(date -u +%F).sql" -y
W d1 delete "$DB-restore-test" -y                         # only the scratch store you made
# a local tool, held and stopped:
df -k "$COPY" && ( umask 077; ditto "$COPY/.wrangler/state" "$WORK/restore/state-$T" ) && diff -rq "$COPY/.wrangler/state" "$WORK/restore/state-$T"
npm install --cache "$WORK/.npm-cache" --prefix "$WORK/rer-$V" "@runeditrun/rer@$V" && ( cd "$COPY" && node "$WORK/rer-$V/node_modules/@runeditrun/rer/bin/rer.mjs" export --non-interactive --output "$WORK/restore/$JOB-$T.rer" )   # $V: the session's one rer VERSION (AGENTS.md), never latest
mv "$COPY/.wrangler/state/v3/observability" "$WORK/aside-$T"   # clean-up; delete it after the walk passes
```

`W` runs each line as its own grant command the way every grant command runs for software with a D1 database: behind the 12-second D1 wait (`put-it-live` step 6), with the checkout's own pinned wrangler, `node_modules/.bin/wrangler`, run from the tool's checkout once `rer install` has installed it. A bare `wrangler` is the global one on the path, and `npx wrangler` silently runs a parent folder's or the global one when the checkout's is missing: every write here goes through `W`, and the global is fine only for a read-only listing (`d1 time-travel info`, `d1 list`), which changes nothing (`take-update`, Traps). `W` is a shell function, since a variable cannot carry the wait's quotes: define it in the same shell as the lines that use it.

`$SCRATCH` is a 0700 folder in the work folder, emptied once the upload is checked: a passing step, never a place data stays. Where the company's policy allows no passing copy outside its accounts, use the provider's point-in-time restore and the tool's own export into its bucket only.

## Traps

- **A stop for a restore point takes down what customers read.** Keep the stop to the copy itself: no retries of a failing export, a copy-on-write clone where the disk offers one.
- **A live D1 export stalls the tool**: while `d1 export` runs, Cloudflare holds the database's other queries and the tool
  can answer 503 for minutes. Before a change
  on a live tool, the Time Travel bookmark is the restore point; an export runs on the manager's schedule for the backup the
  company needs (step 3), never as a step of a change, and a falter right after one is that export, not a new fault.
- **Point-in-time restore replaces the whole database**, good writes included. Count them first; a small damage may be fixed from an export of the damaged rows' earlier state.
- **A changed copy restores only at its own commit.** The tool's archive (for a seed, `rer export`) holds the data, never the copy's source, setup answers or branding file. Record beside each archive the commit it ran (`git rev-parse HEAD`) and restore into a worktree of the company's copy at that commit, never upstream's main or a release tag, which lack the company's migrations and settings. A readable download (CSV, JSON) is for people, not a restore. Keep archives in the work folder, never a folder the checkout tracks (`git status` shows none). After a restore, open the members page: staff can come back without a way to sign in, and are invited again.
- **Files outside the database** (attachments in a bucket) fall out of step with a database-only restore; the tool's own export covers both.
- **A restore test against the live store is not a test.** Always a new scratch store; never delete a store you did not make.
- **A child lasts 15 minutes at most**: a large export or import is split by database, each its own command. An export cut off at its child's expiry (status 143) is discarded and taken again, never kept as a restore point.
- Read counts and samples only, never whole customer records.

## Done when

The last restore point is named in the log before each change; the monthly test restored into a scratch copy whose pages, opened in a browser, show the same counts and sampled records as live; after a real restore, the owner's pages show the records back.
