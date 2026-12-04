# Updating the version on an existing Worker

Use this path when the company authorises a software release on the installation already serving its users.
Keep the normal release, move, cadence, review, restore-point and send checks. Follow explicit company holds.

## Before the change

1. Identify the installing checkout, environment, Business account and grant, Worker, D1, application origin and
   public page from the installation and its runbook. Compare the actual DNS, route and custom-domain targets and
   IDs, workers.dev and preview settings, schedules, queue consumers, bindings and incumbent service. A change to
   any traffic destination or trigger, including reapplying the same domain, is a separate owner decision.
2. Require the publisher's final qualification for the exact signed tag, peeled SHA, released rer pin and native
   adapter used by that checkout. It must cover the version-only command **and** custody-aware, same-D1 put-back
   with the installed configuration. Check the release's migrations against the old code. A flag advertised by
   an outer CLI, a standard deploy dry run or an upload on a development branch cannot establish this.
3. If the release needs pairing, require the released Business door for this kind of origin and the seed's signed
   verifier. When the released door requires `worker_deployment`, take `service` from the settled rer record's
   `worker` and `version_id` from `receipt.provider.versionId`. Check the account, project, `receipt.origin`
   and sole serving version before reporting those fields and the exact app address in that tool's normal
   `session.report working` row. Preserve the other rows and sign-in door. Read
   `rer business call installations.list --json`. Hold before pairing if the reported row's listing, deployment
   or application origin differs from the installation. Use that row's `app` as the only argument to
   `rer business call app.pair --app <app> --json`. The Business must resolve the installation-reported HTTPS
   application origin to this Worker in its own account and recheck ownership at claim time. Match the paired
   installation ID, owner and exact origin to the returned trust (issuer, installation, audience, public keys
   and Business settings trust). Pairing supplies trust for the update. Verify the native owner once the version
   carrying that trust serves. Stage only the qualified pairing inputs privately for the deployment. Preserve
   both the serving import binding and the database import switch. If the door refuses the origin, suggests a
   different address, or requires opening private import, hold before deploy. Never supply a substitute URL or grant.
4. Read the active deployment from the Worker's `/deployments`. Require one version receiving 100% and read
   `/versions/<that id>` for its etag and binding identities. Record the deployment and version IDs, full source
   SHA, fingerprint, D1 ID and fresh bookmark, migration ledger, checkpoints, native owner and pairing state.
   Match custody in the installing checkout. Compare both hosts' uncached HTTPS health with the served identity.
   Record how the prior version preserves access on the extended schema, including any signed owner proof the
   company requires after put-back. Keep secret values and sign-in links out of reads and reports.

## Update and put-back

From the checkout holding the installation's `.rer/deploy`, select the qualified source with the company's changes
preserved and run `rer install`. Recheck the grant, restore point, serving baseline and idle moves immediately before
deployment. Use the producer's qualified invocation. For the D1 grant wrapper below, substitute the tool ID,
installed environment and literal existing env-file path. Include `--allow-seed-defaults` only where qualified.

```sh
MANAGER_ROLL=<tool> rer business run --grant "$G" -- sh -c 'sleep 12; exec "$@"' sh \
  rer deploy --version-only --environment <environment> --env-file <deploy.env> --non-interactive --allow-seed-defaults
```

Use the same grant wrapper, checkout, inputs and target, replacing `--version-only` with `--put-back`
to reactivate the recorded prior version **before** switching source back. Put-back has no dry run. A missing mode,
unsupported migration or grant refusal holds the roll. Leave standard deploy, raw provider activation and trigger
changes outside this procedure.

After each activation, read the sole 100% version again. Match its ID, full SHA and fingerprint across the intended
version receipt, version-specific bindings and both hosts' health. Script settings can advance while both hosts
still serve the old version. Match rer custody to the **current deployment ID**, version ID and etag, even when the
old version returns under a new deployment. Check stock owner access privately, the signed-out page, the D1 ID,
ledger, checkpoints, import state, binding identities, triggers and send count against the restore record.

For required pairing, call `rer business call app.verify_owner --app <app> --json`. Require the Business's fresh
signed POST to `/api/rer/owner-claim-status` on the same application origin. Verify the observed challenge matches
the grant, the same installation, origin, expected owner email and active native owner ID, import state and the
served version ID, full SHA and fingerprint. Use the observation verified by the released door. Match
the returned installation, address, owner, deployment tuple and import state. Record settings delivery
and agent access separately. A private import door may leave settings pending and access refused even
after owner verification. A claimed flag or stock sign-in alone cannot establish the signed observation.
Apply the required owner proof on the restored version too.

On interruption or failed readback, pause dependent work. Read traffic, both hosts, the producer journal, custody
and the current D1 ledger before acting. Use the producer's supported recovery for the observed state. Put back
only if the recorded previous target is still the intended restore version. A second put-back can reactivate the
failed release. Keep applied migrations and newer checkpoints on the same D1. Report the observed serving version,
the pairing result and any outstanding proof separately, even if activation succeeded.
