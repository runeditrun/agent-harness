---
name: set-up
description: Set up a chosen tool and verify the company's first work through the interface it supports.
---

# set-up

The tool live under the company's name and doing its main job from the first time the owner opens it.

Start from the choice in `read_handover` and what the company needs to keep working. Keep access and scratch
private under `work/<tool>/` (absolute paths, files mode `0600`). Avoid the shared `$TMPDIR`.

## Other software

Use the project's supported installation and management interfaces within the company's grants. Check the actual
business behaviour, including exceptions, against the old service. Record the result, any differences and how to
resume, update and undo changes in the tool's runbook. Leave the old service in place until the company authorises a switch.

Use `session.report` to report progress. Until there is a running HTTPS address, use session words and keep the
details in the runbook. Then give the tool's address, product name and last check. For a choice supplied as `words`,
use those exact words as `requested_for` on the tool or its provider request. A repository link identifies the source
only. For a private trial use `rehearsal_ready` and leave `open` false. Report only verified sign-in capabilities.
The deployment and pairing steps below are for catalogue releases.

## Catalogue releases

- `rer clone <listing>` in the company folder clones the seed's catalogue release, checks its commit and prints its
  setup fields. Keep any code change in `DIVERGENCE.md` so the next release merges.
- Make JSON answers from the handover using `rer-setup.json` field names and a `company` object (`name`,
  `timeZone`, `website`, `offers`, `people`, `hours`). Use the seed's own field for colour. `company.offers` takes
  up to 50 objects, each with a `name`, as in `{"company":{"offers":[{"name":"Website monitoring"}]}}`.
  Omit `company.hours` if unknown. Otherwise use an object keyed by `mon` through `sun`,
  e.g. `{"mon":"09:00-17:00","tue":["08:00-12:00","13:00-17:00"],"sun":"closed"}`.
- Before queueing the first deploy, put the approved plain owner mailbox in the seed's declared top-level field
  (`OPERATOR_EMAIL` for Penny, `OWNER_EMAIL` for Uptime). If you cannot confirm a required mailbox, hold that deploy
  and record that it waits for `owner_email`. Pass `--answers` on the deploy itself. If a hook refuses the flag,
  hand back the exact refusal as a publisher issue. Never drop required answers.
- Deploy settings (`MAIL_*`, `TEXT_RELAY_URL`, passwords) go only in the private `--env-file`, even Spool's
  `MAIL_PROVIDER` and `MAIL_RECIPIENTS` listed in `rer-setup.json`.
- For a relay sender, `rer business call mail.sender --tool <name> --address <https-url> --env-file <file>` writes
  the settings. Reissuing can replace the key. For a sender change after deploy, give that call its own private file.
  Under the same grant, run `rer deploy --environment <environment> --env-file <same-file> --set-secret <set_secret>`
  with the entire returned comma-separated list, including unchanged and optional names. Never build it from a diff.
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
- Read the release's health endpoint and customer page signed out, and verify reads through the paired door.
  Keep verification quiet and leave live mail and alert settings in place. In Spool, connect and verify the
  company's project. Use quiet intake for a registered release and build, and record its receipt and what still
  needs real app traffic to prove. Flag gaps that affect readiness and report missing quiet checks to the publisher.
- HappyToHelp, once paired: `rer business call mail.mailbox --address <its workers.dev address> --json > <private
  file>` (never to the screen). Add its settings and both secrets to the env file and apply them with `rer deploy
  --set-secret <their names>`, which builds nothing. Once the secrets are accepted and your other tool work is
  done, hand back with the managed customer mail route pending. The manager reads it at close-out. Keep replies
  as drafts until the route is active.
- `app.setup_answers`, `app.prepare_host` and `app.check_health` are for planned apps, not a tool you set up.
- Save and read back the tool's first real work from the company's handover, site and record, and say where the
  owner can find it. Use the paired `app.access` grant's `resource` (`--seed` is the catalogue `listing`,
  `--installation-id` is the paired `installation_id` from `installations.list`, and scopes come from
  `agent-surface.json`). Give writes an `idempotency_key` and reuse it on retry. Leave customer sends, owner
  sign-ins, payments and public publishing with the owner. Hand back any refusal with the operation, exact
  answer, what is waiting and who can fix it.
- Report `open: true` once the signed-out customer path is usable, the owner claim and agent door read work, and
  you have made the first contribution or recorded what prevents it. Include the release's `sign_in_path` when
  declared. Set `sign_in_door: true` once the claim is verified and the release supports first-owner sign-in.
  The Business makes that link when the owner asks to sign in. Hand back the checks, address, runbook paths and waits. For
  `session.report`'s `words` or tool `note`, say what the owner can use, for example “You can open Uptime and see your monitors.”
