---
name: set-up
description: Put one of the company's chosen tools live at its own address, with the company in it, its owner able to sign in, and its door paired with the Business.
---

# set-up

The tool live under the company's name, usable by its customers, ready for its specialist, from one deploy.

- `rer clone <listing>` in the company folder clones the seed's catalogue release, checks its commit and prints its
  setup fields. Keep any code change in `DIVERGENCE.md` so the next release merges.
- Your files (answers, env, access, scratch) go in `work/<tool>/`, not `$TMPDIR`: the helpers beside you share it and
  use the same names.
- Put the company in as one private answers file, from the handover: the fields `rer-setup.json` asks for and a `company`
  object (`name`, `timeZone`, `website`, `offers`, `people`, `hours`; a colour or owner only in the seed's own field).
  The deploy takes it with `--answers`: no local `rer setup`. Give rer absolute paths.
- Deploy settings (`MAIL_*`, passwords) go only in the private `--env-file`, even if `rer-setup.json` lists them;
  `rer business call mail.sender` gives the mail ones.
- Deploy once, with no dry run (a deploy checks its inputs before it builds): `rer business run --grant <id> -- rer
  deploy --environment <environment> --answers <file> --env-file <file>`, where `hand_off` gives the environment and
  full command on Run Edit Run's hosting (`production` in the company's own account). A first deploy's migrations outlast
  a shell call: start it from the company folder with `<env settings> python3 -I
  pack/skills/manage-on-schedule/long-run.py start <tool>-deploy -- …` (it runs no shell), then `long-run.py wait
  <tool>-deploy` until `exit N`. Change a deployed Worker only through rer, and never rename its ids.
- Report the tool at its address in `session.report`'s tools; `app.pair` knows only a reported tool. Put `app.pair`'s
  `trust_env_file` lines in the tool's env file and apply them with `rer deploy --pair --env-file <file>` under the
  grant, which builds nothing (a rer without `--pair` takes the full redeploy `app.pair`'s `next` names). Then
  `app.verify_owner` in the company's own Cloudflare (on Run Edit Run's hosting the platform claims the owner itself).
- HappyToHelp, once paired: `rer business call mail.mailbox --address <its workers.dev address> --json > <private
  file>` (never to the screen). Add its settings and both secrets to the env file and apply them with `rer deploy
  --set-secret <their names>`, which builds nothing. `GET <RER_MAIL_CONTROL_URL>/<RER_MAILBOX_ID>` with `MAIL_API_KEY` as
  bearer says whether it is on (`routeActive: true`); a route still off a minute after that is reported with its answer.
- `app.setup_answers`, `app.prepare_host` and `app.check_health` are for planned apps, not a tool you set up.
- It is open when, signed out, a customer finds the company's own page and can use it, and the owner can sign in.
  Report `open: true` only on that check and a door call that worked, never because no step is left.
  Its runbook says how to deploy, roll back and sign in. Once `rer signin --environment <environment>` works, every
  tool list reports it with `sign_in_door: true` and its release's `sign_in_path`: his Business makes the link when he
  presses Sign in, so never make or send one.
