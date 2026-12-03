---
name: check-access
description: Verify the company's standing access and prepare the services its tools need.
---

# check-access

Role: business process. Knows providers, not software.

## When

Before any product agent needs a key or the company's cloud account; again whenever `grants[]` changes or a key or grant is refused. If `grants[]` is empty, the check is the session's own access and `creds list` (steps 1 and 2): log what you checked and that the hand-over grants nothing ("first check passed; creds list: no keys; grants: none"), and the jobs need no cloud account. Where grants exist, a cloud account connected to the company's Business at runeditrun.com is the worked example below ("A cloud grant").

## Steps

1. **The session's own access**: `AGENTS.md` "Your access" holds in this session (in a sealed session, its first check passed: `operating/sealed-sessions.md`). If it does not, stop; never set the variables yourself.
2. **List**: `creds list --json` for keys: each should appear routed and `present`. Where the hand-over grants a cloud account through the company's Business, that access is a grant, not a key (below): `rer business call read_handover --json` lists this computer's grants with their state and gap. Record any missing access and the operation it affects.
3. **Prove each grant with one read-only call** (examples below); a grant with no key (a folder and ports on this computer or a server) by a probe file written and removed in the folder, the granted ports free and bindable from inside the session (`nc -z`, then one bind), and the platform's and runtime's versions (the computer's `rer` among them: one that does not load is a host fault, told to whoever starts sessions, `bring-it-up` Traps, "Version drift"); where several jobs share a range, business process writes one band per job in `shared.md` (Addresses) for every range the hand-over fences, local work and a server alike, and one port for the walker's own test targets, before any product agent starts: that table is the one source. Record in `shared.md`: grant, what it reached (account id, organisation, sender domains), mode, proved at.
4. **Do readiness by API** where the access allows (a cloud grant: as one `rer business run --grant` command): a workers.dev subdomain, a bucket to prove storage is on, a sending domain at the mail provider. Each is a write inside the company's own test account.
5. Record what each grant reached and any refusal. Continue work supported by the available access.

## A cloud grant

The Business connection provides standing access to the company's connected Cloudflare account. Each command receives a short-lived credential.

- **The access** is one Business, one paired computer (its agent), the Business's Cloudflare account, and fixed permissions: `workers:write`, `d1:write`, `r2:write`, `queues:write`, `kv:write` and `account:read` (a Worker with its secrets, cron, Durable Objects, static assets and workers.dev address; each D1, R2, KV or Queues resource; what exists). His Cloudflare consent asks for Zone Read and DNS Edit too, so the company's zone is in reach for new names: `cloudflare_dns_create` makes one record for a new name (CNAME to the tool's workers.dev address, A, AAAA or TXT) and `mail.domain` its own-domain mail names; `business_dns_scope_missing` or `business_mail_domain_scope_missing` means the connection predates it: give him the `reconnect_url` once. Workers Routes, zone settings, API tokens, members, billing, analytics, Pages and live logs (`wrangler tail`) are out of reach. It has no lifetime: it stands until the owner presses **Stop**, removes the computer, disconnects Cloudflare, or connects again (a new connection or account ends it and a new access, with a new grant id, stands in its place). `rer business call read_handover --json` makes it when it can stand and names it: `hand_off[].grant_id` (state `approved`, or `pending` with its `gap`), and `grants[]` the same with its permissions. Each permission covers every resource of its kind in the account, never one Worker, database or bucket: touch only what the tool's own records name.
- **The child**: `rer business run --grant G -- <command>` mints one key for that one command and deletes it when the command exits. Only that command sees it, as `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` (every other `CLOUDFLARE_*` or `CF_*` variable is removed from its environment, never from a file it reads), and its output is masked. Each call leaves an audit row in the Business. It lasts at most 15 minutes, and the wrapper stops the command then (SIGTERM, SIGKILL 3 s later); it is never re-minted or extended inside a command. Stop and every end of the access are checked again before each use. A command that runs past its child's end is cut there: that is not your fault; run it again (below).
- **D1 lags the child by a few seconds**: a fresh child is refused by Cloudflare's D1 API for its first few seconds (up to about 6 s measured) while Workers, R2 and Queues already answer, so a command whose first D1 call comes that early stops with `provider-http-401` (a deploy) or `token-scope-missing-d1` (a sign-in), and `cloudflare_request` on D1 can answer `pending` with "Cloudflare refused restricted token provisioning …". Until the platform releases the child only once Cloudflare accepts it, wait 12 seconds after the child starts before any D1 work: `rer business run --grant "$G" -- sh -c 'sleep 12; exec "$@"' sh <command> …` (`put-it-live` step 6), and prove D1 that way (`… sh -c 'sleep 12; exec "$@"' sh wrangler d1 list`), not through `cloudflare_request`. A bare 401 from D1 in a command's first seconds is this gap: run the same command that way, and record it.
- **Never a `CLOUDFLARE_*` or `CF_*` line in a file a command reads** (a deploy's `--env-file`, the software's own input file), whatever its deploy guide says; some tell owners to put the account id and a token there. Check before every run that reads the file: `grep -E '^(CLOUDFLARE|CF)_' "$ENVFILE"` prints nothing.
- **Never a Workers custom domain or route** on a command key: a new name goes through `cloudflare_dns_create` (`address-and-mail`); switching a name already in use is his decision (`cut-over`).
- **A refused command**: read the gap in `read_handover` and record the provider's words. If it requires his own provider sign-in or consent, report a `provider_sign_in` need for that step. Respect Stop and disconnect.
- **Report progress** in one session per job. Start with `started`, report `working` after each step and end `finished` or `stopped` with the reason. Give one plain sentence (200 characters at most) without keys, links or codes. For example, `rer business call session.report --session "$S" --state working --words "Created the app's database."`. An optional `--grant-id` identifies the access.
- **An action only the owner can take** goes in a `finished` report as `--need '{"kind":"provider_sign_in","words":"Connect the company account.","action":"Connect Cloudflare","page":"/business/<id>/settings/hosting","because":"Cloudflare requires your consent."}' --json`, with the actual Business id. Use `provider_sign_in` for his provider sign-in or consent, `payment` for a required payment, `legal` for an agreement only he signs, `cutover` for moving customers off a tool they use today, or `company_review` for a review his company set (include `rule` with its id or the handover line under “Only the owner decides”). Name the one action in at most 60 characters and link to a page in his Business or on `https://dash.cloudflare.com/`. Give one sentence in `because` on why it needs him, and for a decision give `default` as “<option>, because <why>”. If the reply contains `need_dropped`, do the work yourself.
- **Report each tool** with its name, product, address and actual health check, for example `--tools '[{"name":"Status page","product":"<software>","address":"https://…","checked_at":"<UTC>","answered":true,"unproved":[],"owner_steps":[]}]'`. Preserve `"sign_in_door": true` in every helper and combined row for a first-owner door, so he can get a new sign-in link. Otherwise omit it. Report `open: true` only after setup is complete, a signed-out customer can use the tool through submit and every check the tool needs has passed; a check not passed goes in `unproved` and the row stays `open: false`. Include the actual ISO UTC `checked_at` and `answered: true` from that check in the same row. Report a checked but closed page as `open: false` with `note`: one plain sentence (200 characters at most, no keys, links or codes) on why it is not open, in the owner's terms, for example `"note":"US-only, cannot hold an NZ tenancy"`. Never send `open: false` without a note. Send `unproved` and `owner_steps` in every row, `[]` when none, filled only from what you ran: `unproved` names each check you ran that failed or could not prove (`["test mail"]`, why in `note`), `owner_steps` each thing only he can do in that tool (`["Sign in to the mail provider"]`), one short line each; a rehearsal's go-live gate is never one. Say how far the customer got in `--words`.
- **When a command is cut mid-work**: a command stopped at its child's end ends with status 143, or 137 when it outlives the SIGTERM (as `rer deploy` does mid-deploy), and always `Cloud credential cleanup: expired`; run the same command again as a new command (a new child), if the software resumes. A re-run that stops and names a repair (a lock the cut left, a D1 migration left unconfirmed) runs again only after that repair (`put-it-live` step 6; what touches the account goes through the access). Work longer than one child is several commands, one step each (a deploy, a read-back, a sign-in, a removal), so a cut costs one step; the slow local parts (builds, dry runs, walks) need no key.

## A GitHub grant

When a tool's code must live in the company's own GitHub organisation (its copy, or the source it deploys from), the access is a **GitHub grant** through the same Business, never a token anyone creates, pastes or routes. Without one, set the tools up from the seeds' public releases (a local clone is the copy, nothing is pushed: `bring-it-up` step 2); that is not a gap.

- Read `rer business call read_handover --json` for the standing grant and its repositories. It lasts until revoked or stopped.
- **The token**: `rer business run --grant "$GH" -- <command>` (a grant id starting `github-`) gives that one command `GH_TOKEN` and `GITHUB_TOKEN` (every other `GH_*`, `GITHUB_TOKEN` and Cloudflare variable is removed), masked, ended when the command exits, at most an hour. It can push code, workflow files included, to those repositories only: never their settings, deletion, issues, or any other repository. Its `rer` must be one whose `business run --help` names the GitHub grant; an older one refuses the exchange. A stopped cleanup: `rer business cleanup "$LEASE" --github`.

## Example commands

```bash
# The standing access: its id and state, one checked, one read-only call through it (counts and ids only)
rer business call read_handover --json | jq -c '.hand_off[] | {grant_id, state}'
rer business call read_handover --json | jq -c '.grants[] | {id, state, gap, permissions}'
rer business call cloudflare.token --grant-id "$G" --json
rer business call cloudflare_request --grant-id "$G" --request '{"method":"GET","path":"/workers/scripts"}' --json
rer business run --grant "$G" -- wrangler r2 bucket list   # storage switched on
rer business cleanup "$LEASE" --status   # the lease id from the wrapper's cleanup line
# Read the available GitHub grants before using one.
rer business call read_handover --json | jq -c '.github.grants[] | {grant_id, org, repositories, state}'
rer business run --grant "$GH" -- gh api repos/"$ORG"/"$REPO" --jq '.full_name,.permissions.push'
rer business run --grant "$GH" -- git -c credential.helper= -c 'credential.helper=!gh auth git-credential' push https://github.com/"$ORG"/"$REPO".git HEAD:main
# Mail provider: senders and domains
creds run T=RESEND_API_KEY -- sh -c 'printf "Authorization: Bearer %s\n" "$T" | curl -sS -H @- https://api.resend.com/domains'
# Cloudflare through a routed key, where no Business grant exists: the token is active (an account's own token: .../accounts/<id>/tokens/verify), then /accounts, one read per kind the jobs need and readiness (step 4: GET, then PUT once, .../accounts/<id>/workers/subdomain) the same way
creds run T=CLOUDFLARE_API_TOKEN -- sh -c 'printf "Authorization: Bearer %s\n" "$T" | curl -sS -H @- https://api.cloudflare.com/client/v4/user/tokens/verify' | jq -c '.result.status'
```

Any secret a command takes goes by stdin or a 0600 file it reads, never as an argument, so it never appears in a process list: a header through `printf … | curl -H @-` (`printf` is the shell's own and starts no process), HTTP basic auth from a 0600 netrc file (`curl --netrc-file "$F"`, the file `walk.mjs --netrc-file` reads too). A non-secret setting whose name the store also carries goes after `--` with `env`. Under a grant the wrapper sets `CLOUDFLARE_ACCOUNT_ID` itself, to the grant's account; never pass it, or a token, another way.

## Traps

- Use the provider's readiness API for storage, subdomains and sending domains. Record what it returns.
- A deploy tool's messages may disagree about which permissions it needs. Prove with a real read of each resource kind the grant names (Workers, D1, R2, Queues, KV); a write is proved only by the deploy itself.
- The access reads `pending` while a piece is missing (the computer's deploy action, the Business's account, the Cloudflare connection it was made on); its gap names which. A new connection ends it and a new access (a new grant id) stands: read `hand_off` again rather than reuse an old id.
- `cloudflare_request` is the product's own bounded call: lists and deletions of Workers, D1, R2, KV and Queues resources and the account's subdomain, on a 60-second credential, answering counts and resource ids only; a list of Workers answered its count with `resources []`, so it never shows that a name is gone, and a removal's read-back is the removal's own line (`put-it-live`, Traps). Anything else needs `rer business run`.
- `creds` exit 125 means it refused and nothing ran: read the message (it names keys, never values). `rer business run` that cannot get a child says "Business command refused or its credential exchange failed …" and runs nothing. **Run grant commands one at a time**: two exchanges in the second the platform renews his Cloudflare authorisation race, and the loser is refused with that message. So a refusal while nothing else changed (pairing, account, access and connection as before) can be that race: run the same command again, alone, once; if it is refused again, it is a real refusal: read the access's state and gap, and report Cloudflare's own words ("A refused command"). The refused command's `Cloud credential cleanup: unconfirmed` means no child was issued, so there is nothing to clean up (`rer business cleanup <lease> --status` keeps answering `unconfirmed` for it); record the refusal and the re-run.
- Masking covers exact bytes on stdout and stderr only: never base64, URL-encode or write a value to a file.

## Done when

The record names each grant, its scope, the read that proved it and any gap.
