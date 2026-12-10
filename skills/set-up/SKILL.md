---
name: set-up
description: Put one of the company's chosen tools live at its own address, with the company in it, its owner able to sign in, and its door paired with the Business.
---

# set-up

The tool live under the company's name and doing its main job from the first time the owner opens it.

- `rer clone <listing>` in the company folder clones the seed's catalogue release, checks its commit and prints its
  setup fields. Keep any code change in `DIVERGENCE.md` so the next release merges.
- Your files (answers, env, access, scratch) go in `work/<tool>/`, not `$TMPDIR`: the helpers beside you share it and
  use the same names.
- Make a private JSON answers file (mode `0600`) from the handover. Use `rer-setup.json` field names and a `company`
  object (`name`, `timeZone`, `website`, `offers`, `people`, `hours`). Use the seed's own field for colour. If supplied,
  `company.offers` takes up to 50 objects, each with a `name`, as in `{"company":{"offers":[{"name":"Website monitoring"}]}}`.
- Before queueing the first deploy, put the approved plain owner mailbox in the seed's declared top-level field
  (`OPERATOR_EMAIL` for Penny, `OWNER_EMAIL` for Uptime). If you cannot confirm a required mailbox, hold that deploy
  and record that it waits for `owner_email`. Pass the private file with `--answers` on the deploy itself, using absolute paths.
- Deploy settings (`MAIL_*`, passwords) go only in the private `--env-file`; `rer business call mail.sender` gives
  the mail ones. Spool lists `MAIL_PROVIDER` and `MAIL_RECIPIENTS` in `rer-setup.json`; both are deploy settings.
- Deploy once, with no dry run (a deploy checks its inputs before it builds): `rer business run --grant <id> -- rer
  deploy --environment <environment> --answers <file> --env-file <file>`, where `hand_off` gives the environment and
  full command on Run Edit Run's hosting (`production` in the company's own account). A first deploy's migrations outlast
  a shell call: start it from the company folder with `<env settings> python3 -I
  pack/skills/manage-on-schedule/long-run.py start <tool>-deploy -- …` (it runs no shell), then `long-run.py wait
  <tool>-deploy` until `exit N`. Change a deployed Worker only through rer, and never rename its ids.
- Report the tool's address in `session.report`'s structured `tools` row so `app.pair` can find it. Put `app.pair`'s
  `trust_env_file` lines in the tool's env file and apply them with `rer deploy --pair --env-file <file>` under the
  grant, which builds nothing (a rer without `--pair` takes the full redeploy `app.pair`'s `next` names).
- After pairing, use `app.verify_owner` on either hosting option. A successful owner claim verifies that this
  Business's owner is admitted. Read the release's sign-in support and declared public sign-in path without
  submitting the page. During setup, leave every sign-in link unissued: skip `rer signin` (including `--mail`),
  sign-in forms and confirmation links. If the claim door is missing or refuses, record its exact answer and
  report the gap to the seed publisher or platform. Keep the runbook's normal owner sign-in instructions.
- Read the release's health endpoint and customer page signed out. Use `app.access` and a read action through the
  agent door. Keep checks quiet: skip **Send test error**, sample ingest, form submissions, test alerts and other
  actions that can notify.
  In Spool, use `spool.projects.list` to verify the configured project. When a release and build are registered,
  its quiet intake check can verify the key and receiver. Real application traffic proves capture from the app.
  Record unproved checks in the runbook and flag any that affect readiness in
  the structured tool report. Report missing quiet checks to the publisher. Keep the tool's real mail and alert settings.
- HappyToHelp, once paired: `rer business call mail.mailbox --address <its workers.dev address> --json > <private
  file>` (never to the screen). Add its settings and both secrets to the env file and apply them with `rer deploy
  --set-secret <their names>`, which builds nothing. Once the secrets are accepted and your other tool work is
  done, hand back with the managed customer mail route pending. The manager reads it at close-out. Keep replies
  as drafts until the route is active.
- `app.setup_answers`, `app.prepare_host` and `app.check_health` are for planned apps, not a tool you set up.
- Save the tool's first real company work through its paired door, using the handover, site and record.
  Ask `app.access` for the `installation_id` from `installations.list` and the `agent-surface.json` scopes for
  saving and reading that work. Give each write an `idempotency_key` and keep it on retry.
  Read the saved work back through the paired door and say where the owner can find it.
  Leave customer sends, owner sign-ins, payments and public publishing with the owner. If blocked, hand back
  the exact request and refusal and who can fix it.
- Report `open: true` once the signed-out customer path is usable, the owner claim and agent door read work, and
  you have made the first contribution or recorded what prevents it. Include the release's `sign_in_path` when
  declared. Set `sign_in_door: true` once the claim is verified and the release supports first-owner sign-in.
  The Business makes that link when the owner asks to sign in. Hand back the checks, address, runbook paths and waits. For
  `session.report`'s `words` or tool `note`, say what the owner can use, for example “You can open Uptime and see your monitors.”
