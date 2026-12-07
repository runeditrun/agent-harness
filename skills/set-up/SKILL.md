---
name: set-up
description: Choose, adapt and put a company's tool live in its own cloud account (or on a server it gave), filled with the company so its customers can use it, its people in, its mail working, and paired with the Business so agents can run it.
---

# set-up

**Goal**: the tool live at its own address, under the company's name, usable by its customers, ready for its specialist.
**Why**: the person did not connect agents to be handed a form; a tool that opens empty is not set up.

## Choose and adapt

- **Choose**: a tool the person named, as named. Words with no tool: match them to the catalogue (`read_handover`'s
  `catalogue`, or the public `run-<id>` repositories, which list more seeds) or to maintained software, and try its core
  job on a test record first. Software that is not a seed goes in by its documented production install.
- **rer**: one version for the session, the newest published at least 10 minutes ago (npm lists a version before it can
  install). Inside a seed's checkout its own pinned rer runs; never edit a seed's `@runeditrun/rer` pin by hand.
- **Clone a seed at its catalogue release** into `./<seed>` in the company folder, never under `.rer/` (its dev server
  can refuse its own source there), and check `git rev-parse HEAD` equals the catalogue's revision before changing it.
- **Put the company in** through the first door that holds each fact: the seed's set-up answers (`rer setup --answers
  <0600 file>`) and deploy settings; the tool's own command, import or API; or a company migration in its own folder or
  numbered far above the seed's, applied by the deploy. Name, time zone, offer, people, hours, brand, the company's
  website for any check or embed, and the switch that opens it to customers. Never invent a price; say so.
- **A code change**: the least change through the software's extension points, one intent per commit, written in
  `DIVERGENCE.md` so a release can be taken without losing it, with a page for anything the owner must see or change.
  Run the tests of what you touched and walk the change; leave the whole suite (`rer verify`, near an hour) to CI.

## Start a local tool

- Read this company's assigned `CO_PORTS` (`seal.ports` in the starter settings). Give every listener its own
  free port from that range and bind it to `127.0.0.1`. Include the proxy, upstream and admin listeners, plus
  any listeners opened by child processes. Port 0 is excluded. If a component cannot use an assigned port,
  report the bind failure and keep that tool held.
- In a sealed starter session, run assigned-port-capable seeds from the company folder with
  `python3 -I pack/starter/tool-start.py ./<seed> setup --answers <0600 file>`. Resolve file arguments from
  the seed checkout, as for rer run there. Use the same command with `dev` or `preview` to start the tool.
  The helper keeps seven consecutive ports for this checkout and passes the first to rer. If the seed declares
  extra helper listeners, put `--helpers COUNT` before the checkout on its first call. The host launcher
  and seed's pinned rer both need assigned-port support. For the Cloudflare stack, the seed also needs its
  version-matched Miniflare patch in the pnpm lockfile. Keep the managed tool held until those are installed.
- In that same session, reserve each port or contiguous range for a manual listener before starting it:
  `python3 -I pack/starter/tool-start.py reserve LOW[-HIGH]` (for example, `reserve 63260`). The installer
  can declare existing reservations. Record the chosen ports so the next shift reuses them.
- For standalone Vite, use `vite --host 127.0.0.1 --port P --strictPort`, replacing `P` with its assigned port.
- For Caddy 2.10.2 in front of Vite 8.2.2, set the admin address explicitly (Caddy defaults to `localhost:2019`).
  This Caddyfile uses example allocations only. Substitute three distinct ports from the current company's range
  and start Vite on the upstream port. Start the proxy with `caddy run --config Caddyfile --adapter caddyfile`.

  ```caddyfile
  {
      admin 127.0.0.1:63264
      auto_https off
  }
  http://127.0.0.1:63263 {
      bind 127.0.0.1
      reverse_proxy 127.0.0.1:63260
  }
  ```

- For Uptime Kuma 2.5.11, start `node server/server.js` with `UPTIME_KUMA_HOST=127.0.0.1` and
  `UPTIME_KUMA_PORT` set to its assigned port (default 3001). Its own health check is
  `node extra/healthcheck.js` with the same host and port.
- Record the start command, listener assignments and user URL in the runbook. Report a local tool
  `open: true` only after both of your own checks pass: the tool's own health check (the seed's `/health`,
  or the tool's, such as Kuma's) and the actual app route, through the proxy if users enter through it, with
  the expected page or API response for the user's task. Until both pass, keep it held. Inkwell served CSS
  with HTTP 200 while its app failed to start.

## Put it live

- Dry run first (`rer deploy --dry-run --environment production …`), then deploy through the grant behind a 12-second
  wait, since Cloudflare refuses D1 for the first seconds of a fresh key (`provider-http-401`, `token-scope-missing-d1`):
  `rer business run --grant "$G" -- sh -c 'sleep 12; exec "$@"' sh rer deploy …`. Every D1 command takes the same wait.
- **One grant command at a time**: two key exchanges at once race and one is refused. Refused while nothing changed:
  run it once more, alone; refused again, report Cloudflare's own words.
- **Cut at its key's 15 minutes** (exit 143 or 137): run it again; rer resumes from `.rer/deploy/<env>.json`. Make only
  the repair its message names (`owner-state-locked`: delete the lock once no process holds it;
  `uncertain-migration-claim`: compare the migration's SQL with the database). Never edit `d1_migrations` or write rows
  into a deployed database by hand.
- **No `CLOUDFLARE_*` or `CF_*` line** in any file a command reads; the grant sets both. Set the account's workers.dev
  subdomain under the grant before the first deploy (`workers-subdomain-missing`).
- **Never change a Worker outside rer**: `wrangler rollback`, a setting changed by dashboard or API, or `rer deploy
  --set-secret` with two or more names (it drops the CPU limit) make rer refuse the Worker (`owned-resource-replaced`),
  and the owner's way in goes with it. Settings belong in the seed's deploy configuration.
- **A free plan's daily limits are the account's**: past D1's free rows every tool in the account fails until 00:00 UTC
  (`code: 7500`). Read the account's usage (`wrangler d1 info`, `d1 insights`) before and after each deploy and pick each
  cron so the account stays under half of each limit. Workers Free gives a request 10 ms of CPU ("Error 1102" past it).
- **Read it back**: `rer smoke` (seeds pinned to rer 0.2.180 or later) or `/health` naming the deployed commit, then the
  crons and mail settings the software declares, read from the account; a miss is set again and said.

## Give the company agent its native tool grant

At first setup, or when returning to an installed tool, check the manager's setup receipt for the chosen
operation. Match the serving release, origin and installation to the company's installation record. Check the
tool's documented installer entry and its effective policy, including Stop and Pause.

Use the tool's own setup client from the ordinary manager session. If the client already holds a grant, have
it check native identity or grant metadata first. Otherwise use the documented self-service entry when the
tool authenticates this company's agent as the installer, including when the native owner is already claimed.
Request the quiet operation's minimum scope and target under the company's standing approval. Keep the
credential inside the client's private store. A cloud deployment receipt establishes where the tool runs.
The tool must independently recognize the manager as the principal entitled to the grant.

Verify the resulting grant through the client's authenticated metadata read. Compare the installation,
agent, target, effective scope and current validity privately. Report the tool, operation, UTC and whether
those checks passed. Keep native identifiers, credentials and customer records out of model input and logs.
Grant verification takes no sample work item. Leave dispatch to the tool's next genuine work signal.

If the serving release lacks an installer entry or requires a person's session, record the dependency on the
tool maintainer's installer adapter and continue with the next tool. Keep a missing readback marked unknown.
Leave owner sign-in, recovery, owner setup tokens, direct storage writes, settings delivery, pairing, imports
and policy changes outside this grant step. Resume through the ordinary manager once the supported entry serves.

For a watched HappyToHelp installation, record its verified take using the [release disposition](../manage-on-schedule/SKILL.md#record-the-release-disposition).
The locked runner owns the [private installer client](../../starter/README.md#happytohelp-installer-grant).
Use its dated outcome in the pass log for follow-up. The runner never passes the key or bearer to the provider.
The admitted bound-work seat acquires the verified client under the pass lock. Use the ordinary work signal
only after qualification of the exact serving Worker. An expired or refused authority stays visible in the pass log.

The paired Lamp and Spool jobs use a separate [Business-issued path](../../starter/README.md#business-issued-lamp-and-spool)
with a verified native sponsor. An existing read watch retains its read scope. Record those receipts under their
own authority and record first native setup only after the tool verifies the installer-issued grant.

## Address, mail, people, pairing

- **Addresses**: start on workers.dev. A new name on the company's domain is yours (`rer business domain attach`, or
  `cloudflare_dns_create`); moving a name customers already use is a switch (`skills/move-in`).
- **Domain proof**: set the company's domain from its site (`business.domain.set`) if needed. Publish the returned
  proof TXT using the granted DNS door, then call `business.domain.prove --method txt`. Use `--method cloudflare`
  for a zone in the connected account. Read `proof.proved` and retry `txt_not_found` while DNS propagates.
- **Mail**: provision the tool's relay sender with `mail.sender` and install its returned settings privately. For
  confirmed subscriber mail, use the tool's subscriber relay after strong domain proof where it supports one. For
  general customer or staff mail, set `mail.domain` with a sender on the chosen name and Workers Paid. Use a fresh mail
  subdomain if the apex is in use. Preserve existing DMARC.
- **Postal address**: when a tool needs it, use the address published on the company's site and fill the tool's
  first-run answers yourself. If the site gives none and the address is required, bring one decision with the other
  answers ready.
- **People**: the owner, the staff with the least role each needs (they accept their own invitations), and an operator
  account for agents. Mint the owner's way in last, into a 0600 file, and report `sign_in_door: true` where the tool has
  one, so the person can make a fresh link themselves. Changing a tool's owner email: change the email the Business
  signs for it in the same step, or every signed door refuses (`invalid_grant`).
- **Pair** each supported seed with the Business. Call `app.pair` and deploy the returned trust settings through the
  supported deploy path. If the installed version lacks the door, keep setup moving and record what the specialist
  can use today.
- **Report the receipt.** After the deploy is read back and you have seen the owner's sign-in succeed (the owner
  sign-in redeemed, or an owner session in the tool read with its grant; never a health probe or a minted link
  alone), call:
  `rer business call app.receipt --app <listing> --origin <the prepared https origin> --release
  '{"commit":"<checked-out source_revision>","version":"<release version>"}' --health
  '{"checked_at":"<last health check, ISO>","answered":true}' --owner
  '{"email":"<read_handover owner_email>","signed_in_at":"<ISO>"}'`. Success reads `connection: "agent_managed"`:
  installed, running, managed through your access, not yet claimed. A 409 names the fix:
  `self_host_receipt_not_prepared` calls for `app.prepare_host` (or the owner preparing a workers.dev address);
  `_origin_mismatch`, `_release_mismatch`, `_owner_mismatch` and `_unhealthy` each name theirs. A 400
  `self_host_receipt_invalid` names the `path`. Send it again after a new address, a re-pinned release or an owner
  change, since the old receipt then stops reading as current.
- **Claim, or your own access.** Read `self_host.owner_check` in `installation.status`.
  - Not `false`: call `app.verify_owner` right after the accepted receipt. Until the owner is claimed the Business
    sends the tool no settings (name, owner name, timezone) and no agent policy. Read the native owner claim and
    `settings.state` and `settings.code`, and follow the actual reason. For `no-linked-installation`, check the
    intended pairing. For `owner-not-claimed` or a claim refusal, follow the release's native owner claim path
    yourself, and bring it to the owner only when no one but the owner can do it. If the owner is claimed and
    settings are `pending` with `import-door-off`, use the installed release's documented sponsor settings path only
    with its required role and authorized session and when company policy permits. The owner handles their own
    sign-in and approval. See [operate](../operate/SKILL.md#business-access-readiness) for tool-specific paths. Run
    `app.verify_owner` again after a settings change. Confirm settings are `delivered` before calling `app.access`
    with only the scope the job needs. Record unresolved codes and continue setup that can proceed. Enabling the door
    leaves adoption, undo and any live switch subject to their own sponsor and policy checks.
  - `false`: the release has no owner check, so the Business sends it nothing, and that is not the owner's task.
    Write the tool's own profile yourself, with the access you already have, as part of set-up: the company's name, the
    owner (`read_handover` `owner_name` and `owner_email`) and the timezone, and whatever else the tool's own settings
    hold. Read it back from the tool. Then read the company's policy (`read_policy`, the Business-wide credential;
    a task token is refused) and manage the tool under it ([operate](../operate/SKILL.md#business-access-readiness)).
    `app.access` and the paired import stay unavailable.
- **Connect uptime to status and on-call** with the tools' supported deliveries. For Uptime and Lamp, set Uptime's
  `LAMP_INTAKE_ORIGIN` to the Lamp public page's HTTPS origin in the existing private deploy settings. Take a restore
  point and use the normal deploy command. The setting authorises the Lamp webhook destination. Create the source in
  Lamp's Connected tools and keep the full delivery URL private. Read Uptime's effective routes and Lamp's source
  rules before enabling the destination. An all-destinations route also selects a newly enabled webhook. A mapped
  Lamp intake can notify operators, and a publish rule can notify subscribers. Use draft-only rules and verify the
  delivery recipients for the exact route before connecting it. Enable the starter's paired tool watch separately.
- **The company's own copy of the code**: `github.access.ask`; installing the GitHub App is the person's click.

## Done when

The tool passes `skills/prove-it` at its live address, its available door is paired, its receipt is accepted
(`agent_managed`), its owner is claimed when the release has an owner check (`self_host.owner_check` not `false`) or its profile
written and read back when it has none, and its runbook covers start, deploy, rollback, backups and sign-in. Report `open: true` only when a person can
use the tool. For an error tracker,
set up the project and send its first tagged proof event yourself. Carry on with the source SDK when you have access.
