# Choosing a D1 put-back target

1. Under the installation's deployment exclusion, identify the actual Worker version to be activated, its signed
   release and each serving D1 binding and database ID from provider readback and installation custody. Verify the
   publisher signature against trusted anchors, repository, tag object, peeled commit and tree for that exact
   target. Verify a signed roll-forward candidate the same way. An old restore entry or a successful health read
   alone cannot establish coverage.
2. For each bound D1, read its migration ledger in place through the existing grant. Determine its authoritative
   table and shape using the installed deployer's ledger contract (including legacy histories). Keep one complete
   successful Wrangler JSON response from `SELECT *, COUNT(*) OVER () AS ledger_total FROM d1_migrations`
   against that database ID. Use the actual ledger table name. Preserve every state, hash and row; a filtered
   list, an unresolved ledger transition or an uncertain installation identity holds the put-back.
3. Run the pack's helper against the publisher repository. It reads the binding's migration SQL from the deployment
   declaration at the immutable verified commit. For Wrangler ledgers with no hash/state columns, supply
   `--untracked-source <verified-commit>` only when installation history establishes those exact SQL bytes for
   every such row. Verify the deploy adapter uses the declared SQL for this binding (match names and bytes
   to its configured migration directory when it deploys files). Missing or inconsistent input is unknown coverage.

   ```sh
   python3 -I pack/skills/manage-on-schedule/put-back-migrations.py "$repo" "$verified_commit" "$binding" "$ledger_json"
   ```

4. Any difference in either direction, changed bytes, an unconfirmed claim, unavailable evidence or failed check
   refuses deployment. Record the installation, target tag and full commit, D1 reference, counts, differences or
   missing evidence, and the operations at risk: subject erasure, export and import. Keep serving the current version.
   Keep the D1, applied ledger, outstanding requests with their status and original restore point intact. Record the
   compatible signed roll-forward tag and full commit after checking it against the same ledger; if none verifies,
   say so and keep the hold. Keep this disposition in the private record across wakes.
5. Equal coverage clears only this comparison. Check the target's catalogue/portability qualification on the applied
   schema, ordinary release and company gates (holds, health, active moves, authority, tests, dry run and restore
   evidence) and the tool's supported put-back procedure. Recheck the bound D1, ledger, serving version and target
   before activation if the exclusion lapsed. A put-back refusal leaves the forward release's adoption decision intact.
