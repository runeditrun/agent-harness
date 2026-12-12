---
name: set-up
description: Set up a chosen tool and verify the company's first work through the interface it supports.
---

# set-up

Read [access and owner limits](../../AGENTS.md) first. Match the exact `wanted` choice and purpose.
Verify `keep` read-only and stop there. Use separate runbooks and `work/<tool>/` folders per choice
(absolute paths, private files mode `0600`). Follow [Move the work](../process-move/SKILL.md) for replacements
and for `owner_workflow` even when no source is named.

Keep checks quiet and live routes, mail and alerts unchanged. Issue no sign-in links. Skip `rer signin`
(including `--mail`), sign-in forms and confirmation links. Leave customer sends, owner sign-ins, payments
and publication with the owner. For a private trial use made-up details only, including during moves.

Check existing business records read-only, even in private trials. Keep test writes out of them,
even temporarily. Use an isolated workspace for write tests or record the check as unproved.
Carry out authorised setup, quiet work and requested changes, then read back what you saved.

## Report and hand back

Report local progress in `session.report` words. Without verified HTTPS, keep connection details in the
runbook. Give no address, `tools` row, Open or owner access claim. Keep verified HTTPS siblings in `tools`
and omit `tools` when empty. Hand native checks and precise blocks to the manager.

Only the manager closes Setup. On the selected desktop refresh `rer business call read_handover --json`.
End unless `stopped` is false. For each local outside choice copy the same current `wanted[]` item's
`words` to `requested_for` and opaque `selection_id` to `selection_id` exactly. If either is missing,
masked (`[credential]`), clipped or uncertain, use words only. Never guess or reuse an old pair.

Close with `rer business call session.report --json`, `session`, `state`, `words` and `--local-results @<file>`
(private JSON array, one row per verified choice, omit flag if empty). Set `outcome` to `completed` only
on `finished` after native readback proves the current request, or `failed` for confirmed failure on
`finished` or `stopped`. For failures name the missing input when known in an optional `note` of one plain
sentence up to 200 characters. Omit links, addresses, paths, connection details, secrets and personal data.

Check JSON stdout even on failure. Count a choice accepted only on exit zero with matching `session` and
`state` and one `local_results` row for it echoing the exact pair, outcome and any note. Record missing,
different or uncertain replies as unconfirmed. Never infer success or resend an uncertain report.
On `code` `session_selection_changed`, reread the JSON handover. End unless `stopped` is false. For any
selection change discard stale pairs and verify current instructions against native state read-only
before reporting with fresh pairs. Never replay the move or reuse an outcome. Omit unverified choices.

As soon as you independently verify a running tool's HTTPS `address`, send a working report with a `tools` row
for that address, `name`, `product` and known `version`. Include `checked_at` and `answered` together
after checking, plus any `unproved` checks and verified public `sign_in_path`. Copy exact `wanted[].words`
to `requested_for` on each outside row and its provider need. Never report a repository as the installation.
Use distinct real workspace addresses where available. One address holds one row. Omit `tools` on close
to retain all working reports, or include the complete list.

Keep `open` false until the check answers, the signed-out customer path works and the checks below pass.
For a healthy, verified private trial, set `answered: true`, `rehearsal_ready: true` and `open: false` on its row.
Say in `note` whether a gate enforces it or the owner requested rehearsal without a gate.
Hand back the checks, saved work, address, runbook and any precise block with who can clear it.

## Other software

Identify the project from `words` and any `source_url`. Start with `owner_workflow`. Fill gaps from `reason`, `replaces`, the
company site, record and `handover.jobs`.

- Find the installation through the record, `installations.list` and authorised provider inventory.
  If absent, use the project's supported install method for a verified release only where this company’s
  hosting and grants cover its runtime and storage. Managed seed access cannot deploy outside projects.
- Discover native API, CLI or import operations, auth and side effects from the running version's docs,
  schema or client source. Verify the workspace by authenticated read. Keep credentials out of arguments,
  logs and redirects. List and match objects before writing or retrying.
- Save the first authorised quiet work from company practice, such as a private draft. Read it back by ID
  and compare normal and exception behaviour with the old service before reporting open.
- In the record’s `tools/<tool>.md`, leave source, version, workspace, object IDs, runtime and API addresses,
  scoped access by reference, repeatable lookup, write and verification calls with safe placeholders,
  expected and observed results, next action, update and undo.

Only in the Connect setup session, if the owner’s provider sign-in or consent unlocks work now, ask once
with `session.report --need @<file>`. Give `kind: provider_sign_in`, `requested_for`, `words` naming permission
and task, a distinct stable `action` (60 characters max), `because` explaining why only the owner can act
and a verified `page` (`/business/<id>/…` or `https://dash.cloudflare.com/…`). Without a valid route or
in a scheduled pass, report the block and record how to resume.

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
  deploy --environment <environment> --answers <file> --env-file <file>`, using `environment` and
  the command in the matching `hand_off[].prompt` for managed hosting (`production` in the company’s own
  account). A first deploy's migrations outlast a shell call: start it from the company folder with `<env settings> python3 -I
  pack/skills/manage-on-schedule/long-run.py start <tool>-deploy -- …` (it runs no shell), then `long-run.py wait
  <tool>-deploy` until `exit N`. Change a deployed Worker only through rer, and never rename its ids.
- Report the tool's address in `session.report`'s structured `tools` row so `app.pair` can find it. For a custom domain include
  `worker_deployment` with `service` and `version_id` from the installing checkout on each report.
  Put `app.pair`'s `trust_env_file` lines in the tool's env file and apply them with `rer deploy --pair --env-file <file>` under the
  grant, which builds nothing (a rer without `--pair` takes the full redeploy `app.pair`'s `next` names).
- After pairing, use `app.verify_owner` on either hosting option. A successful owner claim verifies that this
  Business's owner is admitted. Read the release's sign-in support and declared public sign-in path without
  submitting the page. If the claim door is missing or refuses, record its exact answer and
  report the gap to the seed publisher or platform. Keep the runbook's normal owner sign-in instructions.
- Read the release's health endpoint and customer page signed out, and verify reads through the paired door.
  In Spool, connect and verify the company's project. Use quiet intake for a registered release and build, and
  record its receipt and what still needs real app traffic to prove. Flag gaps that affect readiness and report
  missing quiet checks to the publisher.
- HappyToHelp, once paired: `rer business call mail.mailbox --address <its workers.dev address> --json > <private
  file>` (never to the screen). Add its settings and both secrets to the env file and apply them with `rer deploy
  --set-secret <their names>`, which builds nothing. Once the secrets are accepted and your other tool work is
  done, hand back with the managed customer mail route pending. The manager reads it at close-out. Keep replies
  as drafts until the route is active.
- `app.setup_answers`, `app.prepare_host` and `app.check_health` are for planned apps, not a tool you set up.
- Save and read back the tool's first quiet work from the company's handover, site and record, and say where the
  owner can find it. Use the paired `app.access` grant's `resource` (`--seed` is the catalogue `listing`,
  `--installation-id` is the paired `installation_id` from `installations.list`, and scopes come from
  `agent-surface.json`). Give writes an `idempotency_key` and reuse it on retry. Hand back any refusal with
  the operation, exact answer, what is waiting and who can fix it.
- For customer use, report open only after the owner claim and paired read succeed and you have made
  the first contribution or recorded what prevents it. Set `sign_in_door: true` only for a verified claim
  with declared first-owner sign-in. The Business makes that link when the owner asks to sign in.
