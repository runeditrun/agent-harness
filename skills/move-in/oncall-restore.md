# Restore Oncall before adopting PagerDuty

Oncall 0.5.59 can undo a paused PagerDuty import through its journal. Final `account-adopt` creates native workspace
records and closes that undo. Before adopting, make and prove a full Oncall installation restore point. Keep
PagerDuty in service and read-only throughout the move.

## Establish access and capture the restore point

1. Discover the installation and grants with `rer business call read_handover --json`. Use the saved PagerDuty
   account through `oncall.imports.pagerduty` with `imports:write` and an active administrator sponsor. Adoption
   also needs `access:write` and a confirmed policy permitting the reviewed access increase. Apply into the paused
   journal, reconcile, and review the native preview and person links. Hold `account-adopt` while proving recovery.
2. Record the serving Oncall release, its applied migration ledger, the original installation and database from its
   deployment record, the owner mapping, and counts for native records and the saved import journal. Use one
   consistent pre-adoption snapshot. Keep custody inside the company, in a private directory and owner-only files.
3. On Cloudflare, the hosting grant is the backup and provisioning door. Run the relevant command as
   `rer business run --grant "$HOSTING_GRANT" -- <command>`. It supplies `CLOUDFLARE_ACCOUNT_ID` and
   `CLOUDFLARE_API_TOKEN` to the child. Verify that the grant covers D1 export, creation and restore on the new
   database, and Workers deployment and removal for the disposable destination. With the D1 name from the original
   deployment record, capture the hosted snapshot using
   `wrangler d1 export "$SOURCE_DB" --remote --output "$PRIVATE_SQL"`.
   Oncall .59's `rer export` and `rer import` operate on local installation data. The agent import door and the
   Archive screen use different formats. Use the documented [installation archive][data] for the whole move-in journal.

## Prove the restore

1. For a hosted snapshot, replay the private provider SQL in a new private SQLite file and use SQLite backup to
   load it into a stopped, disposable local Miniflare D1 for the exact release checkout. Identify the file for the
   configured `DB` binding under `.wrangler/state/v3/d1/miniflare-D1DatabaseObject`. The provider SQL may contain
   literals larger than Wrangler's SQL statement limit. Check the migration ledger and native and journal counts
   against the source. For a local source, stop dev and preview first. Run
   `rer export --output exports/pre-adoption.rer` from the checkout holding that snapshot. Record the archive size,
   table counts, part count and SHA-256 alongside the installation, release and reviewed plan.
2. Create a second checkout at the same release with its own empty persistence. Leave first services, demo data and
   owner setup until after import. Stage the exact archive in that checkout at mode 0600, verify its size and SHA-256
   against the private custody record (for example, `shasum -a 256 exports/pre-adoption.rer`), then run
   `rer import --input exports/pre-adoption.rer --yes`. Use the compatible rer version recorded with the proof.
   A `target_not_empty` refusal means the destination is occupied. Keep its data intact and use a fresh destination.
3. Compare each archived table's source and restored counts, including the saved file and journal. Account for the
   new restore audit entry and any documented recovery holds. Check the saved file through Move in, and open an
   existing service, rota or incident in the restored workspace. Run `rer setup --answers FILE --non-interactive`
   with the receiving owner and the archived active administrator's `company.restoreAdministratorId`. Check the
   owner can sign in, the mapped person is the original administrator, paging is held, and sessions and credentials
   remain installation-local. If a subject was erased after the snapshot, enforce the newer erasure journal with
   `rer import --journal exports/current.rer` alongside the other import flags.

## Prove the hosted replacement

1. Use the hosting grant to create a uniquely named D1 with `wrangler d1 create "$TARGET_DB"`. Record its ID and
   query `sqlite_master` for product tables before restoring. Proceed with an empty D1 owned by this restore.
   Use a fresh local import of the same verified `.rer` archive for the hosted transfer, before owner setup or
   adding any data. With that local D1 stopped, use the [SQL packer](d1-restore-sql.py) on its SQLite file.
   It bounds large literals to fit D1's statement limit and checks all table rows before writing private SQL.

   ```sh
   python3 pack/skills/move-in/d1-restore-sql.py "$RESTORED_SQLITE" --output "$TARGET_SQL"
   rer business run --grant "$HOSTING_GRANT" -- wrangler d1 execute "$TARGET_DB" --remote --file "$TARGET_SQL" --yes
   rer business run --grant "$HOSTING_GRANT" -- wrangler d1 export "$TARGET_DB" --remote --output "$READBACK_SQL"
   python3 pack/skills/move-in/d1-restore-sql.py "$RESTORED_SQLITE" --compare "$READBACK_SQL"
   ```

   Keep Wrangler export output private because it can include a temporary download link.
2. Deploy the exact Oncall release as a separate Worker on its own `workers.dev` address, with its `DB` binding
   pointing to the verified new D1. Use the release's built Worker and asset configuration and the same hosting
   grant. For a rehearsal choose `MAIL_PROVIDER=none`, leave paging off and bind no sender, vendor or Business
   credentials. Set `AUTH_ORIGIN` to the new address and supply the intended owner plus fresh session and one-time
   setup secrets through private deployment inputs. Claim the owner at the new address and select the original
   administrator in **Open your restored workspace**. Retire the setup token and revoke the proof session.
3. Verify the same native records and journal at the hosted address, fresh owner access, and the mail and paging
   holds. Keep the exact archive and counts-only receipt in the company's record. Dispose of rehearsal Workers
   and D1 databases and verify their absence. Hold adoption until this works under the ordinary manager's grant.

## Put back after adoption

Use the proved archive and empty-destination procedure. Reconcile any post-adoption writes and later erasures
before replacing service. Establish fresh credentials and scoped integration grants for the replacement, and keep
paging and agent execution held during verification. Prepare the exact address, routes, identity and cutback in
[the company's decision](../decide/SKILL.md). Wait for the owner's go before switching any live tool, including
switching back to the replacement. Verify the live paths and record the switch and its readback. Never redeploy
Oncall 0.5.54 or earlier over adopted data.

[data]: https://run-oncall.com/docs/data
