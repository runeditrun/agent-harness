---
name: set-up
description: Choose, adapt and put a company's tool live on its chosen hosting. Set up its people, sign-in, mail and Business pairing where supported, prove what works, and report what still needs enablement or proof.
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

## Choose the deploy command

For a Business, run `rer business call read_handover --json` in the company folder. Stop if it says `stopped`.
Read `hosting`, `environment`, `grants` and `hand_off`. Use `cloudflare.token` with the standing grant ID to get the
command or the access gap. Look up tool arguments with `rer business tools --json` or MCP `tools/list`.

- **Run Edit Run hosting (`managed`).** Run Edit Run's agents deploy to Run Edit Run's account. The company can
  proceed without a Cloudflare account. Follow `hand_off[].prompt` to save the managed bridge in the company folder
  and set `BRIDGE` to its absolute file URL. Use the proxy command there or from `cloudflare.token` for each Cloudflare
  command. Use the assigned `--environment` for deploy, sign-in and migrations. If the grant, proxy or environment
  is missing, report a platform configuration gap and keep other setup moving.
- **Company Cloudflare hosting (`assisted`).** Use the owner's connected account through
  `rer business run --grant <id> -- <command>` for deploy and the checkout's Wrangler. Run one grant command at a
  time. The exchange checks D1 readiness before releasing a credential with D1 permissions. If a command is refused
  before anything changed, retry once alone and report any remaining refusal. Set up the account's `workers.dev`
  subdomain under the grant if the deploy reports `workers-subdomain-missing`.
- **A server the company gave you, or setup without a Business.** Use the hosting access the company supplied and
  the software's documented production commands.

## Put it live

- Dry run first with `rer deploy --dry-run --environment <env>` where the installer supports it, then use the
  applicable command above for deployment. Use the seed's production environment on company hosting and the
  assigned environment on Run Edit Run hosting. On both Cloudflare routes, keep `.rer/deploy/` and its private
  environment file in the checkout that deployed the tool. Keep `CLOUDFLARE_*` and `CF_*` out of files read under
  the grant so the command uses the access that grant supplies.
- If a grant command is cut at its expiry (exit 143 or 137), run it again. rer resumes from `.rer/deploy/<env>.json`.
  Follow the named recovery. For `owner-state-locked`, remove the lock only once no process holds it. For
  `uncertain-migration-claim`, compare the migration's SQL with the database. Never edit `d1_migrations` or write
  rows into a deployed database by hand.
- Use rer for Worker changes and rollbacks to keep its ownership record valid. Put Worker settings in the seed's
  deploy configuration and use its supported rer deploy path for secret changes.
- On the company's Workers Free account, D1's daily limits apply across tools and reset at 00:00 UTC. Read account
  usage before and after deploying (`wrangler d1 info`, `d1 insights`) and choose crons so the account stays under half
  of each limit. Workers Free gives a request 10 ms of CPU.
- Read back the deployed commit from `/health` where the tool reports it, the scheduled crons and the installed mail
  settings. Fix and report discrepancies. Use the seed's `rer smoke --environment <env>` where supported (rer 0.2.180
  or later) in a proof environment where its declared test actions and any owner mail go only to test data and a designated recorder
  or test inbox. On a live tool, use the read-only checks when smoke would write test records or mail the real owner.

## Address and DNS

- For Cloudflare deployments, start at the tool's `workers.dev` address. Moving an address customers already use is
  a switch under [move-in](../move-in/SKILL.md). Keep the live site and customer routes in service until the company
  decides to switch.
- For domain proof, use `business.domain.set` with the company's domain from its site if the Business still needs it recorded.
  If the Business's connected Cloudflare account already has the active zone, call
  `rer business call business.domain.prove --method cloudflare`. Otherwise, including on Run Edit Run hosting
  without a connected account, publish the returned TXT through the company's authoritative DNS and call
  `rer business call business.domain.prove --method txt`. Read `proof.proved` and retry `txt_not_found` or
  `resolver_unavailable` after a short wait.
- Use `cloudflare_dns_create` only for an unused name below the Business's domain, with the owner's active zone and
  granted Zone Read and DNS Edit. For a new CNAME, A or AAAA record, give the Worker name and the setup session
  that reported its verified `workers.dev` address. Configure the routing through the tool's supported custom-address
  setup and check the resulting HTTPS route. On Run Edit Run hosting, use the company's existing DNS authority for
  any required records. If you lack access there, give the DNS administrator the exact record to publish and continue
  at `workers.dev`.

## Mail

- **Owner relay.** When the relay is configured and the Business owner has a verified address, call `mail.sender`
  with the tool's reported name and HTTPS address. Owner relay setup can proceed before domain proof. Install the
  returned settings with the tool's supported deploy command and save the one-time `MAIL_API_KEY` privately in its
  0600 environment file. Calling again replaces the key, so deploy the replacement with the tool. The normal
  `MAIL_RELAY_URL` sends from Run Edit Run's configured sender only to the Business owner's verified address.
  For room accounts the relay provides owner mail only.
- **Subscriber relay.** Use the separate subscriber calls where supported after strong domain proof (DNS TXT or
  Cloudflare). Send only to confirmed subscribers on that tool's list, including eligible subscribers carried
  with `mail.subscribers.carry`, which sends no mail. For new subscriptions, check `subscribe_hostnames` and
  `subscribe_unavailable` from `mail.sender` against the actual form URL. If you proved the domain since the last
  issue, obtain and deploy the new settings. The shared managed `workers.dev` hostname is ineligible for the form.
  An eligible address under the proved domain can use it when Turnstile is configured there.
  [Mail relay contract](https://app.runeditrun.com/agents/mail-relay.md)
- **Company-domain customer and staff mail on Run Edit Run hosting.** The sender through Run Edit Run's account is
  pending platform enablement. `mail.domain` refuses managed grants and the managed proxy refuses `send_email`
  bindings. Domain proof and the owner or subscriber relay cannot enable general mail, including customer sign-in,
  verification and staff invitations. Report the platform gap and mark each required flow it blocks as unproved.
  Continue the rest of setup under the chosen hosting.
- **Company-domain mail on company Cloudflare hosting.** Use `mail.domain` with the approved deploy grant, the
  Business's active zone in the connected account and one to ten sender addresses exactly on the chosen name.
  Use `recipients: anyone` for customers and staff. It requires Workers Paid and Email Sending consent. Bring an
  upgrade to the owner as a payment decision. The default `owner` mode can work on Workers Free with the
  verified Business owner address, Email Routing Addresses consent as well, and Cloudflare destination verification.
  If it returns `owner_must_verify`, have the owner complete Cloudflare's verification and check again.
  For `business_mail_domain_scope_missing`, use the returned Hosting reconnect link for the owner's consent.
  For `business_mail_domain_not_offered`, report missing platform configuration.
- Use a fresh sending subdomain if existing mail would be affected and preserve existing DMARC. Cloudflare manages
  sending records. A new apex needs existing DMARC. A new subdomain with MX or SPF needs its own DMARC. Deploy the
  returned `send_email` binding, `MAIL_PROVIDER=cloudflare` and `MAIL_FROM` in a tool that supports them.
  `ready` gives configuration to deploy. Check the installed settings, plan eligibility and delivery separately.
- **Delivery evidence.** Relay `accepted` means queued. In `mail.sends`, `handed_on` means the provider accepted it.
  `mail.sends` covers the relay only. For each required mail path, open its proof message in the designated recorder
  or test inbox and read the sender address and domain, recipient and subject. Use an eligible test recipient.
  For owner-only mail use a recorder or a test installation whose verified owner inbox is designated for proof.
  Keep the company's own owner inbox out of tests. Report where the proof ran. Without observed receipt, report
  mail as unproved.

## People, sign-in and pairing

- **Postal address**: when a tool needs it, use the address published on the company's site and fill the tool's
  first-run answers yourself. If the site gives none and the address is required, bring one decision with the other
  answers ready.
- **People.** Set up the owner, give staff the least role each needs, and use a separate operator account for agents.
  Staff accept their own invitations. When changing a paired tool's owner email, update the email the Business signs
  for it in the same step to avoid `invalid_grant`.
- **Human sign-in.** For a Worker on the company's connected Cloudflare account with a supported first-owner door,
  report `sign_in_door: true` in `session.report`. The Business makes a fresh one-time link when the owner presses
  **Sign in**. On Run Edit Run hosting, leave that flag unset and use the tool's own sign-in. Report the release's
  public `sign_in_path` when it has one, including for other tools that use native sign-in. Read it from
  `surfaces.app.signIn.path`, the installer's `signInPath` or the tool's public sign-in route verified while signed out.
  Report only the same-origin pathname, without a query, fragment or credential. An available page alone leaves
  sign-in unproved. Use the tool's separate proof sign-in for checks and keep its link in a 0600 file, deleted after use.
  Keep sign-in links out of reports and mail. The owner handles their own provider sign-in and consent.
- **Pairing.** For a supported reported Worker on the company's own `workers.dev` subdomain, call `app.pair`,
  deploy the returned trust settings and call `app.verify_owner`. For a supported planned self-hosted app, use
  `app.prepare_host` and call `app.verify_owner` after deployment to verify its native owner. On Run Edit Run
  hosting, use the hosted app's supported integration. Where no pairing door is available, record what the specialist
  can use today.
- **Connect uptime to status and on-call** with the tools' supported deliveries. For Uptime and Lamp, set Uptime's
  `LAMP_INTAKE_ORIGIN` to the Lamp public page's HTTPS origin in the existing private deploy settings. Take a restore
  point and use the normal deploy command. The setting authorises the Lamp webhook destination. Create the source in
  Lamp's Connected tools and keep the full delivery URL private. Read Uptime's effective routes and Lamp's source
  rules before enabling the destination. An all-destinations route also selects a newly enabled webhook. A mapped
  Lamp intake can notify operators, and a publish rule can notify subscribers. Use draft-only rules and verify the
  delivery recipients for the exact route before connecting it. Enable the starter's paired tool watch separately.
- **The company's own copy of the code**: `github.access.ask`; installing the GitHub App is the person's click.

## Done when

The company can use the live tool for its job. Follow [prove-it](../prove-it/SKILL.md) for the signed-out customer
walk and a separate signed-in proof. Confirm the owner's actual way in and open the proof message for each required
mail flow. Pair the tool where supported and record start, deploy, rollback, backups and sign-in in the runbook.
For an error tracker, set up the project and send its first tagged proof event with outbound actions off. Carry on
with the source SDK when you have access.

In `session.report`, include each tool's `checked_at` and `answered` for checks you ran, and the full tool list when
closing setup. Set `open: true` only when the required live checks pass. Otherwise set `open: false`, name the missing
checks in `unproved`, and say in `note` what works and what it is waiting for. Record a platform gap as a `fault` and
keep the work that can proceed moving.
