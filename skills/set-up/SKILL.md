---
name: set-up
description: Put one of the company's chosen tools live at its own address, with the company in it, its owner able to sign in, and its door paired with the Business.
---

# set-up

The tool live under the company's name, usable by its customers, ready for its specialist.

- Clone a seed at its catalogue release into `./<seed>` in the company folder. Put the company in (name, time zone,
  offer, people, hours) through the seed's set-up answers, the tool's own import or a migration of its own. Keep any
  code change in `DIVERGENCE.md` so the next release merges.
- Deploy with rer under the grant: `rer business run --grant <id> -- rer deploy --environment <environment>`, where
  `hand_off` gives the environment and full command on Run Edit Run's hosting (`production` in the company's own account).
  Change a deployed Worker only through rer, and never rename its ids.
- A first deploy with many migrations runs past a shell call's ten minutes and is cut mid-migration. Start every deploy
  from the company folder with `<env settings> python3 -I pack/skills/manage-on-schedule/long-run.py start <tool>-deploy --
  rer business run --grant <id> -- rer deploy …` (it runs no shell), then `long-run.py wait <tool>-deploy` until `exit N`.
- Before the first deploy, `rer business call mail.sender` gives the tool's mail settings. They go only in the deploy's
  `--env-file`: local `rer setup --answers` runs the tool on this computer, so leave mail out of its answers file.
- Pair the tool so agents can work it: `app.pair`, add its `trust_env_file` values to the tool's env file and redeploy as
  before (not `--version-only`: that is for custom domains, and workers.dev tools refuse it), then `app.verify_owner` in
  the company's own Cloudflare (on Run Edit Run's hosting the platform claims the owner itself).
- HappyToHelp mails customers once it is open and reported: `rer business call mail.mailbox --address <its workers.dev
  address> --json > <private file>` (never to the screen). Add its settings and both secrets to the tool's env file and
  deploy again, running the `--set-secret` step rer names. It is on when `GET <RER_MAIL_CONTROL_URL>/<RER_MAILBOX_ID>`,
  with `MAIL_API_KEY` as bearer, answers `routeActive: true`.
- It is open when, signed out, a customer finds the company's own page and can use it, and the owner can sign in.
  Its runbook says how to deploy, roll back and sign in. Once `rer signin --environment <environment>` works, every
  tool list reports it with `sign_in_door: true` and its release's `sign_in_path`: his Business makes the link when he
  presses Sign in, so never make or send one.
