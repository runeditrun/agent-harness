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
2. **Before a change**, prefer an online backup or the provider's bookmark (on live D1, the bookmark alone). Record its time, path or id, counts by kind and a few record IDs in `tools/<job>.md`. For a local export, stop writers if the tool requires it. If export fails or needs the owner's fresh proof, report the version, step and refusal. Take a stopped copy per the runbook: stop all writers, copy and compare the complete durable state (including database sidecars), then restart. Keep private settings under their existing custody. Run a newer rer exporter from its own package in the work folder (below) without changing the checkout's pin or lock.
3. **Scheduled backup**: where point-in-time restore falls short of the company's retention window, export daily under standing access into the company's bucket. Date each backup, prune to the window and record it. Prefer the tool's export for files and settings as well as tables. If local export is unavailable, repeat the stopped copy below.
4. **Test the latest backup monthly** in a fresh scratch store. Give a local worktree at the backup's commit its own state, private settings, runner folders and ports. Disable external actions. Use the tool's documented restore procedure. For a rer archive, stage a private (0600) copy at `.rer/recovery/good.rer` in the scratch checkout and run `rer import --input .rer/recovery/good.rer --yes` before setup populates it. Start the tool, use its proof sign-in (`prove-it`) and compare counts with the backup baseline. Open sampled records at their original links in a browser. Log the minutes, then stop and remove only the scratch resources you made, including sign-in links.
5. **For a real restore**, hold writes and take a restore point of the damaged state for undo. Compare it and the tool's history with the last good point. Keep later good additions and edits, and leave deliberate deletions in effect. Recover just the affected records where possible. For a replacement, restore as in step 4 with the latest erasure journal where supported (for rer, add `--journal .rer/recovery/later.rer`, a private later archive of this installation). If an erasure blocks the restore, choose a point or repair that honors it. Replay only missing good changes through the tool's own routes, preserving links and relationships without repeating external actions. Check counts, original links and intended absences in scratch before switching, then at the usual address before reopening writes.
6. **Runtime state clean-up**, for state a runtime keeps beside the tool's data (a trace store, a cache) past the bound `tools/<job>.md` names: turn its writer off where nothing reads it, by a setting outside the copy (the start block or the company's tools environment); then: stop, restore point of the tool's data, move the runtime folder aside on the same disk, start, prove by the walk, and delete it once nothing holds it open: `perl -e 'alarm 30; exec @ARGV' lsof -nP +D <folder> 2>/dev/null` prints nothing (exit 142: the limit stopped it, so read again the same way; never with `-b`, which skips the reads `+D` needs and finds nothing). Until then the undo is moving it back with the tool stopped.
7. **Record** restore points, backups and tests in `tools/<job>.md` and the log. For a real restore, record what was recovered, replayed or lost (including regenerated history) and any owner decision in `incidents/`.

If any later work would be lost or a conflict cannot be resolved, give the owner the count and kind and wait for his decision before replacing data. A copy outside the company's accounts or spending beyond its cap also needs his decision.

## Example commands

```bash
W() { rer business run --grant "$G" -- sh -c 'sleep 12; exec "$@"' sh node_modules/.bin/wrangler "$@"; }   # in the tool's checkout; each W line is one command with its own child
W d1 time-travel info "$DB" --json                        # the current bookmark: the restore point
W d1 time-travel restore "$DB" --bookmark "$BOOKMARK"     # a real restore: everything after it is discarded
W d1 export "$DB" --remote --output "$SCRATCH/$DB-$(date -u +%F).sql"
W r2 object put "$BUCKET/backups/$DB-$(date -u +%F).sql" --file "$SCRATCH/$DB-$(date -u +%F).sql" --remote
W d1 create "$DB-restore-test" && W d1 execute "$DB-restore-test" --remote --file "$SCRATCH/$DB-$(date -u +%F).sql" -y
W d1 delete "$DB-restore-test" -y                         # only the scratch store you made
# With local writers stopped, DATA is the durable state directory from the tool's runbook.
POINT="$WORK/restore/state-$T"
df -k "$WORK" && mkdir -p "$WORK/restore" && mkdir -m 700 "$POINT" && cp -Rp "$DATA" "$POINT/data" && diff -rq "$DATA" "$POINT/data"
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
- **A changed copy restores only at its own commit.** The tool's archive (for a seed, `rer export`) holds the data, never the copy's source, setup answers or branding file. Record beside each archive the commit it ran (`git rev-parse HEAD`) and restore into a worktree of the company's copy at that commit, never upstream's main or a release tag, which lack the company's migrations and settings. A readable download (CSV, JSON) is for people, not a restore. Keep archives in the work folder, never a folder the checkout tracks (`git status` shows none). After a restore, open the members page: staff can come back without a way to sign in, and are invited again.
- **Files outside the database** (attachments in a bucket) need a matching restore point. Check which stores the tool's export covers.
- **A child lasts 15 minutes at most**: a large export or import is split by database, each its own command. An export cut off at its child's expiry (status 143) is discarded and taken again, never kept as a restore point.
- Read counts and samples only, never whole customer records.

## Done when

The log names the restore point before each change and records how long the monthly test took. After a real restore, recovered and replayed records open at their original links for the same people as before. The incident accounts for later work.
