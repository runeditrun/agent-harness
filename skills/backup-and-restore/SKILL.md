---
name: backup-and-restore
description: Keep each tool's data recoverable: a restore point before every change to loaded data, scheduled backups inside the company's accounts, a monthly restore test, a real restore. Use before changes, daily, monthly, and when data is damaged.
---

# backup-and-restore

Role: manager of the tool (and the product agent during set-up). The host through the Business's standing access (`check-access`, "A cloud grant"): `d1:write` for a database's bookmark, export or restore, `r2:write` to keep a copy in the company's bucket; each command gets its own child of at most 15 minutes. Backups stay inside the company's own accounts: a copy anywhere else is "where data lives", the owner's decision. Never in evidence or the record.

## When

Before any import, migration, bulk edit, restore or update of loaded data, local or live (a restore point). Daily from `watch` (the backup is fresh). Monthly (a restore proved). When data is lost or wrong (a real restore, usually inside `incident`).

## Steps

1. **Know the stores.** Confirm the company, installation and store IDs for the source, backup and destination against the runbook and provider inventory. Include every database, bucket, queue, key-value store and durable file location. Record missing stores.
2. **Before a change**, prefer an online backup or the provider's bookmark (on live D1, the bookmark alone). Record its time, ID or path and baseline in the runbook and log before changing data. Stop writers for local exports that require it. If local export fails or needs the owner's fresh proof, record the version, step and refusal. Stop all writers, copy and compare the complete durable state, including database sidecars, then restart. Keep private settings under their existing custody.
3. **Scheduled backup.** Where point-in-time restore falls short of the company's retention window, export daily under standing access to the company's bucket. Use a fresh dated name and prune to the window after verifying the upload. For each backup, record the commit, counts and sampled IDs from the backup point, and which stores it covers. Prefer the tool's export for files and settings as well as tables. Use a stopped copy if local export is unavailable.
4. **Test the latest backup monthly** in an isolated scratch installation at the backup's commit, with its own stores, settings and ports. Restrict access and disable external actions. Follow the tool's runbook. For local v2 rer recovery, install its pinned dependencies before importing. Stop dev or preview, stage the private (0600) archive at untracked `.rer/recovery/good.rer`, and import into empty state with `node "$RER_BIN" import --input .rer/recovery/good.rer --yes` (archive CLI below). Remove staged archives before setup or start, including after failure. Compare counts with the backup baseline and open sampled records and links in a browser using `prove-it`. Record the result and elapsed minutes. A failed check or missing baseline leaves the test unproved. When the test is done, stop it and remove the scratch resources you made.
5. **For a real restore**, hold normal writes and external actions, and back up the damaged state for undo. Compare it and the tool's history with the last good point. Keep later good additions and edits, deliberate deletions and access revocations. Recover just the affected records where possible. Before restoring in scratch, verify the backup against the installation's current erasure controls using the tool's documented recovery path. For local rer import, use `--journal .rer/recovery/later.rer` with a private later archive of this installation only if that path enforces the tool's erasure policy. Where the tool retires whole archives at an erasure epoch, verify that the archive meets the current floor before staging it. If the check rejects the archive, leave it out of the repair and use a recovery source the tool still permits. Use the tool's selective recovery or replay routes to apply only the still-missing changes where they preserve original IDs and relationships. Reconcile external state, including payments and queued jobs, so actions run at most once. Verify counts, original links, expected absences and allowed and denied access in scratch and at the usual address before resuming writes and external actions. If proof fails, undo any switch and keep writes and external actions held.
6. **Runtime state clean-up**, for state a runtime keeps beside the tool's data (a trace store, a cache) past the bound `tools/<job>.md` names: turn its writer off where nothing reads it, by a setting outside the copy (the start block or the company's tools environment); then: stop, restore point of the tool's data, move the runtime folder aside on the same disk, start, prove by the walk, and delete it once nothing holds it open: `perl -e 'alarm 30; exec @ARGV' lsof -nP +D <folder> 2>/dev/null` prints nothing (exit 142: the limit stopped it, so read again the same way; never with `-b`, which skips the reads `+D` needs and finds nothing). Until then the undo is moving it back with the tool stopped.
7. **Record** restore points, backups and tests in `tools/<job>.md` and the log. For a real restore, record what was recovered, replayed or lost (including regenerated history) and any owner decision in `incidents/`.

**When the import needs an empty installation.** Restore the last good archive into isolated scratch at its recorded commit, with its matching settings and current erasure authority. Use that copy to find the missing records. Keep the damaged installation's current state as the starting point for the repair so its later work, audit history and operator access survive. A create route that assigns a new ID cannot recover a record at its original link.

If no selective route preserves IDs, a stopped, agent-owned local installation can use a transactional storage repair if you can identify the exact missing IDs, their required related rows and any later restrictions. Rehearse on a copy of the damaged state. List the exact expected row changes and counts before the repair, including related rows. Recheck the targets and related rows against the plan. Skip rows already present with the expected values, stop on conflicts and insert only the missing rows. Before committing, compare the actual changes across affected stores with the plan, including changes made by triggers and cascades. Roll back on any unexpected insert, update or deletion. Check data integrity, original links, deliberate absences, later additions and edits, and current access before switching the repaired copy in. Keep the damaged state for undo and log the recovered IDs. If you cannot establish the current erasure state, isolate the writes or verify the relationships, keep the repair on hold.

If any later work would be lost or a conflict cannot be resolved, give the owner the count and kind and wait for his decision before applying the repair. A copy outside the company's accounts or spending beyond its cap also needs his decision.

## Example commands

```bash
W() { rer business run --grant "$G" -- sh -c 'sleep 12; exec "$@"' sh node_modules/.bin/wrangler "$@"; }   # in the tool's checkout; each W line is one command with its own child
W d1 time-travel info "$DB" --json                        # the current bookmark: the restore point
W d1 export "$DB" --remote --output "$SCRATCH/$DB-$T.sql"
W r2 object put "$BUCKET/backups/$DB-$T.sql" --file "$SCRATCH/$DB-$T.sql" --remote
# With local writers stopped, DATA is one verified physical state directory, separate from WORK.
POINT="$WORK/restore/state-$T"
LINKS=$(find "$DATA" -type l -print) && test -d "$DATA" && test -z "$LINKS" &&
  df -k "$WORK" && mkdir -p "$WORK/restore" && mkdir -m 700 "$POINT" &&
  cp -Rp "$DATA" "$POINT/data" && diff -rq "$DATA" "$POINT/data" >/dev/null
npm install --cache "$WORK/.npm-cache" --prefix "$WORK/rer-$V" "@runeditrun/rer@$V" &&
  RER_BIN="$WORK/rer-$V/node_modules/@runeditrun/rer/bin/rer.mjs"
# After preparing the archive CLI, stop dev or preview before exporting.
mkdir -p "$WORK/restore" &&
  ( cd "$COPY" && node "$RER_BIN" export --non-interactive --output "$WORK/restore/$JOB-$T.rer" )
mv "$COPY/.wrangler/state/v3/observability" "$WORK/aside-$T"   # clean-up; delete it after the walk passes
```

Use absolute paths for `WORK` and `DATA`, keep the restore destination outside `DATA`, and use a fresh dated `T` for each attempt. Check space before copying. If a store uses symlinks, map and back up the confirmed physical stores separately. Record a copy only after comparison succeeds. Set `V` to the session's rer version (AGENTS.md) and invoke its package directly for archive transfers, leaving the checkout's pin and lock in place.

Define `W` in the tool's checkout after `rer install`. It uses the pinned Wrangler and the D1 wait (`put-it-live` step 6). Run the upload after a successful export.

`$SCRATCH` is a 0700 folder in the work folder, emptied once the upload is checked: a passing step, never a place data stays. Where the company's policy allows no passing copy outside its accounts, use the provider's point-in-time restore and the tool's own export into its bucket only.

## Traps

- **A stop for a restore point takes down what customers read.** Keep the stop to the copy itself: no retries of a failing export, a copy-on-write clone where the disk offers one.
- **A live D1 export stalls the tool**: while `d1 export` runs, Cloudflare holds the database's other queries and the tool
  can answer 503 for minutes. Before a change
  on a live tool, the Time Travel bookmark is the restore point; an export runs on the manager's schedule for the backup the
  company needs (step 3), never as a step of a change, and a falter right after one is that export, not a new fault.
- **Keep what the archive omits.** Use the company's source commit (`git rev-parse HEAD`), migrations and settings. Confirm that the backup format supports restoration and keep archives in the private work folder. Check that current staff can sign in.
- **Linked stores** (such as attachments in a bucket) need matching restore points. Some provider bookmarks replace the entire live store. Prove the recovery and account for later work before applying one.
- **A child lasts 15 minutes at most**: a large export or import is split by database, each its own command. An export cut off at its child's expiry (status 143) is discarded and taken again, never kept as a restore point.
- Read counts and samples only, never whole customer records.

## Done when

The log names the restore point before each change and records how long the monthly test took. After a real restore, recovered and replayed records open at their original links for the people currently entitled to them. The incident accounts for later work.
