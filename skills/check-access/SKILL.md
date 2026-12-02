---
name: check-access
description: Confirm the session's access came through its environment with no other login in reach, prove every grant read-only (keys through creds run, cloud access through the Business's standing access and rer business), do readiness by API, and ask once for the rest. Use before any agent needs a key or the company's cloud account, and when a grant changes.
---

# check-access

Role: business process. Knows providers, not software.

## When

Before any product agent needs a key or the company's cloud account; again whenever `grants[]` changes or a key or grant is refused. If `grants[]` is empty, the check is the session's own access and `creds list` (steps 1 and 2): log what you checked and that the hand-over grants nothing ("first check passed; creds list: no keys; grants: none"), and the jobs need no cloud account. Where grants exist, a cloud account connected to the company's Business at runeditrun.com is the worked example below ("A cloud grant").

## Steps

1. **The session's own access**: `AGENTS.md` "Your access" holds in this session (in a sealed session, its first check passed: `operating/sealed-sessions.md`). If it does not, stop; never set the variables yourself.
2. **List**: `creds list --json` for keys: each should appear routed and `present`. Where the hand-over grants a cloud account through the company's Business, that access is a grant, not a key (below): `rer business call read_handover --json` lists this computer's grants with their state and gap. A key missing from the store, a key not routed, or a cloud account not yet connected (no `hand_off`, or one `pending` with a gap only he can close) goes into the question (step 5). Never try another way in.
3. **Prove each grant with one read-only call** (examples below); a grant with no key (a folder and ports on this computer or a server) by a probe file written and removed in the folder, the granted ports free and bindable from inside the session (`nc -z`, then one bind), and the platform's and runtime's versions (the computer's `rer` among them: one that does not load is a host fault, told to whoever starts sessions, `bring-it-up` Traps, "Version drift"); where several jobs share a range, business process writes one band per job in `shared.md` (Addresses) for every range the hand-over fences, local work and a server alike, and one port for the walker's own test targets, before any product agent starts: that table is the one source. Record in `shared.md`: grant, what it reached (account id, organisation, sender domains), mode, proved at.
4. **Do readiness by API** where the access allows (a cloud grant: as one `rer business run --grant` command): a workers.dev subdomain, a bucket to prove storage is on, a sending domain at the mail provider. Each is a write inside the company's own test account, allowed without asking.
5. **Ask once** about the access still missing (a missing key the hand-over's own words already speak to, "carry on without it", is not asked again: his words are the answer, recorded in `shared.md` Grants with the `creds has` check that shows when it arrives): with a Business, report one need per owner action (below). For each item, give the page, the owner's exact click, a check you run without seeing a value (`creds has NAME`; for a cloud account `rer business call read_handover --json`, its `hand_off` state), and what continues after. Record the block (`operating/record.md`, "Blocked on the owner"), do everything that needs none of it, and end the session: never wait or poll for the key or the access (whoever starts sessions starts a later one).
6. **Log** one line per grant and one for the question.

## A cloud grant

When the company's Cloudflare account is connected to its Business at runeditrun.com, cloud access is never a token anyone creates, pastes or stores, and never a request or an approval: connecting Cloudflare on the Business is the owner's consent (Cloudflare's own page, the account he ticked), and from then on each of the Business's computers with the deploy action has **standing access** there. Each command gets its own short-lived key. Never ask for, hold or paste a Cloudflare token, and never ask him to approve access.

- **The access** is one Business, one paired computer (its agent), the Business's Cloudflare account, and fixed permissions: `workers:write`, `d1:write`, `r2:write`, `queues:write`, `kv:write` and `account:read` (a Worker with its secrets, cron, Durable Objects, static assets and workers.dev address; each D1, R2, KV or Queues resource; what exists). No zone permission exists: DNS, Workers Routes, zone settings, API tokens, members, billing, analytics, mail, Pages and live logs (`wrangler tail`) are out of reach. It has no lifetime: it stands until the owner presses **Stop**, removes the computer, disconnects Cloudflare, or connects again (a new connection or account ends it and a new access, with a new grant id, stands in its place). `rer business call read_handover --json` makes it when it can stand and names it: `hand_off[].grant_id` (state `approved`, or `pending` with its `gap`), and `grants[]` the same with its permissions. Each permission covers every resource of its kind in the account, never one Worker, database or bucket: touch only what the tool's own records name.
- **The child**: `rer business run --grant G -- <command>` mints one key for that one command and deletes it when the command exits. Only that command sees it, as `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` (every other `CLOUDFLARE_*` or `CF_*` variable is removed from its environment, never from a file it reads), and its output is masked. Each call leaves an audit row in the Business. It lasts at most 15 minutes, and the wrapper stops the command then (SIGTERM, SIGKILL 3 s later); it is never re-minted or extended inside a command. Stop and every end of the access are checked again before each use. A command that runs past its child's end is cut there: that is not your fault; run it again (below).
- **D1 lags the child by a few seconds**: a fresh child is refused by Cloudflare's D1 API for its first few seconds (up to about 6 s measured) while Workers, R2 and Queues already answer, so a command whose first D1 call comes that early stops with `provider-http-401` (a deploy) or `token-scope-missing-d1` (a sign-in), and `cloudflare_request` on D1 can answer `pending` with "Cloudflare refused restricted token provisioning …". Until the platform releases the child only once Cloudflare accepts it, wait 12 seconds after the child starts before any D1 work: `rer business run --grant "$G" -- sh -c 'sleep 12; exec "$@"' sh <command> …` (`put-it-live` step 6), and prove D1 that way (`… sh -c 'sleep 12; exec "$@"' sh wrangler d1 list`), not through `cloudflare_request`. A bare 401 from D1 in a command's first seconds is this gap: run the same command that way, and record it.
- **Never a `CLOUDFLARE_*` or `CF_*` line in a file a command reads** (a deploy's `--env-file`, the software's own input file), whatever its deploy guide says; some tell owners to put the account id and a token there. Check before every run that reads the file: `grep -E '^(CLOUDFLARE|CF)_' "$ENVFILE"` prints nothing.
- **Never attach a Workers custom domain** under a cloud grant (`put-it-live` step 1); addresses stay on workers.dev until the owner decides a cutover.
- **The computer, once**: pair it with `rer business connect --business ID`; the owner approves the code it prints. A computer he pairs needs **Run software commands** (deploy) ticked under **Computers**.
- **The owner's clicks**, signed in to his Business, once: **Connect Cloudflare**, then, on Cloudflare's own page, signed in under the login that holds the company's account, he ticks that account, leaves **Account API Tokens Write** on, and authorizes. One account ticked is the account; with several, he picks one on his Setup page. That is all: nothing is approved after it, and nothing expires.
- **When a key cannot be made**: `rer business run` says "Business command refused or its credential exchange failed …" and runs nothing, or `cloudflare_request` answers with Cloudflare's refusal. Report Cloudflare's own words to the owner, never a cause guessed from our records. If the refusal calls for his action, report the need below. A `pending` access names its gap in its own words: report that too. Stop is his: while he has pressed it, commands are refused and no session is started; never work around it.
- **Tell him how it goes**: report `started` when your work begins, `working` after each step, and `finished` or `stopped` with the reason, each with one plain sentence for him (at most 200 characters, never a key, link or code) and the same `--session` every time: `rer business call session.report --grant-id G --session S --state working --words "Created the app's database."` (`--grant-id` is optional; without it the report names the computer's live access). Sessions belong to the Business: a session given a session id at its start keeps it, and a later session takes a new one. His Business shows each report at once. Every word is yours, in plain words: what you did, what you need, the limit you met, why you stopped (his page shows them as you wrote them and adds none). **The finish**: with `finished`, add `--tools '[{"name":"Status page","product":"<software>","address":"https://…","checked_at":"<UTC>","answered":true}]'`, one per tool you set up, its https address and your own last check of it (a read of that address: when, and whether it answered), and `"open"`: send `true` only once the owner has done the tool's own finish step (Finish setup, or its equivalent, so its set-up door is closed) and its customer page, read signed out (the `prove-it` run, again now), takes a customer through (needs `answered: true`); `false` otherwise, and while his finish step is outstanding, name it in `need.words`; his page says "Answered its first check at [time]" from it, and reads "set up" only when every tool is `open`, never "Live". A tool with a first-owner door (a sign-in the owner claims on first visit) adds `"sign_in_door": true`, in this and every later report of it: it is what shows his "New sign-in link" for that tool; a tool with none omits it.
- **A need** carries one owner action. Give the step and what it changes in `need.words`, a specific button label
  (at most 60 characters) in `need.action`, and a path on his Business or an `https://dash.cloudflare.com/` address
  in `need.page`. Put `<option>, because <why>` in `need.default`. Only the newest report in a session shows its need.
  Keep independent open asks in separate sessions with names unique to the reporting computer. Name the specific tool,
  computer or other target in the button label when it distinguishes the action. The same label replaces the earlier
  ask across sessions. Reuse that label on updates and keep the need on its reports until resolved, then omit it.
  For a missing Domains tick during setup, fill in his Business id, a short slug unique to this computer, and a short
  name he recognizes in Computers. Report it as `working` while setup continues. Once all tool helpers have reported
  their starts and only his action remains, finish this session with the need still attached.

  ```sh
  rer business call session.report --session setup-domain-<computer-slug> --state working --words "I need your decision on setting the company domain." \
    --need '{"words":"Tick Domains for <computer> in Computers so I can set the domain you supplied, or leave it off to keep using the temporary addresses.","action":"Allow Domains for <computer>","page":"/business/<id>/settings/agent","default":"Leave Domains off, because I can prepare your tools at their temporary addresses."}' --json
  ```
- **When a command is cut mid-work**: a command stopped at its child's end ends with status 143, or 137 when it outlives the SIGTERM (as `rer deploy` does mid-deploy), and always `Cloud credential cleanup: expired`; run the same command again as a new command (a new child), if the software resumes. A re-run that stops and names a repair (a lock the cut left, a D1 migration left unconfirmed) runs again only after that repair (`put-it-live` step 6; what touches the account goes through the access). Work longer than one child is several commands, one step each (a deploy, a read-back, a sign-in, a removal), so a cut costs one step; the slow local parts (builds, dry runs, walks) need no key.

## A GitHub grant

When a tool's code must live in the company's own GitHub organisation (its copy, or the source it deploys from), the access is a **GitHub grant** through the same Business, never a token anyone creates, pastes or routes. Without one, set the tools up from the seeds' public releases (a local clone is the copy, nothing is pushed: `bring-it-up` step 2); that is not a gap. If `rer business tools` does not list `github.access.ask`, the Business has no GitHub door yet: the same holds.

- **Ask** (the deploy action is enough): `rer business call github.access.ask --org "$ORG" --repos '["<repository>"]' --reason "<one sentence>" --json`: the organisation's login, at most 10 repository names to create or push to, and why. It issues and creates nothing; its `page` is where he approves or declines. Use its Business path (`/business/<id>/approve`) in `need.page` and give your `need.default` for working without the grant.
- **His one click** on that page: **Approve** (1 hour). Before it, the page shows him what is missing and nothing else: **Connect GitHub** (as an owner of the organisation) and, while Run Edit Run's GitHub App is not on the organisation, **Install Run Edit Run on <org>** (Only select repositories is enough), then **Check again**. Approve creates the missing repositories, private, with his own GitHub account; one his account cannot push to cannot be approved.
- **Its state**: `rer business call read_handover --json | jq '.github'`: `ask.state` is `waiting`, `declined` or `approved`; each grant in `grants` names its organisation, repositories, end and `command`. Declined is his answer: deploy from the public releases and do not ask again unless he says so.
- **The token**: `rer business run --grant "$GH" -- <command>` (a grant id starting `github-`) gives that one command `GH_TOKEN` and `GITHUB_TOKEN` (every other `GH_*`, `GITHUB_TOKEN` and Cloudflare variable is removed), masked, ended when the command exits, at most an hour and never past the approval. It can push code, workflow files included, to those repositories only: never their settings, deletion, issues, or any other repository. Its `rer` must be one whose `business run --help` names the GitHub grant; an older one refuses the exchange. A stopped cleanup: `rer business cleanup "$LEASE" --github`.

## Example commands

```bash
# The standing access: its id and state, one checked, one read-only call through it (counts and ids only)
rer business call read_handover --json | jq -c '.hand_off[] | {grant_id, state}'
rer business call read_handover --json | jq -c '.grants[] | {id, state, gap, permissions}'
rer business call cloudflare.token --grant-id "$G" --json
rer business call cloudflare_request --grant-id "$G" --request '{"method":"GET","path":"/workers/scripts"}' --json
rer business run --grant "$G" -- wrangler r2 bucket list   # storage switched on
rer business cleanup "$LEASE" --status   # the lease id from the wrapper's cleanup line
# A GitHub grant: ask, read its state, then one command with its token (push through gh's credential helper; nothing is stored)
rer business call github.access.ask --org "$ORG" --repos "[\"$REPO\"]" --reason "Keep the company's copy of this tool in its own organisation." --json
rer business call read_handover --json | jq -c '.github | {ask, grants: [.grants[] | {grant_id, org, repositories, state, expires_at}]}'
rer business run --grant "$GH" -- gh api repos/"$ORG"/"$REPO" --jq '.full_name,.permissions.push'
rer business run --grant "$GH" -- git -c credential.helper= -c 'credential.helper=!gh auth git-credential' push https://github.com/"$ORG"/"$REPO".git HEAD:main
# Mail provider: senders and domains
creds run T=RESEND_API_KEY -- sh -c 'printf "Authorization: Bearer %s\n" "$T" | curl -sS -H @- https://api.resend.com/domains'
# Cloudflare through a routed key, where no Business grant exists: the token is active (an account's own token: .../accounts/<id>/tokens/verify), then /accounts, one read per kind the jobs need and readiness (step 4: GET, then PUT once, .../accounts/<id>/workers/subdomain) the same way
creds run T=CLOUDFLARE_API_TOKEN -- sh -c 'printf "Authorization: Bearer %s\n" "$T" | curl -sS -H @- https://api.cloudflare.com/client/v4/user/tokens/verify' | jq -c '.result.status'
```

Any secret a command takes goes by stdin or a 0600 file it reads, never as an argument, so it never appears in a process list: a header through `printf … | curl -H @-` (`printf` is the shell's own and starts no process), HTTP basic auth from a 0600 netrc file (`curl --netrc-file "$F"`, the file `walk.mjs --netrc-file` reads too). A non-secret setting whose name the store also carries goes after `--` with `env`. Under a grant the wrapper sets `CLOUDFLARE_ACCOUNT_ID` itself, to the grant's account; never pass it, or a token, another way.


## Asking through your agent

Where your agent asks the owner before a command (Claude Code in its default mode, Codex outside its sandbox),
- **Read with the file tools, not the shell**: read and search with your agent's own tools (Claude Code's Read, Grep and Glob),
  which do not ask inside this folder, never `cat`, `head`, `sed -n`, `grep`, `ls` or `node -e` in a shell command. Write a file
  with its Write tool, never `cat > file <<EOF`.
- **One stable command per kind**: write each the same way every time, its prefix first and nothing in front (no `cd … &&`,
  `export`, `VAR=` or a variable holding the command): rer as above, `npx -y --cache .rer-home/npm @runeditrun/rer@VERSION`
  with the session's one VERSION written out, never the prompt's `@latest` (where it needs a setting that form
  lacks, one wrapper made once and always called by the same path, never a second one), every cloud step as
  `rer business run --grant "$G" -- …`, every report as `rer business call session.report …`.
- **One command per stage, not per screen** (install, dry run, deploy, sign-in, console set-up, proof): a tool's console steps
  and walks are tracks of the one `node .rer/walk/check.mjs` (`skills/prove-it`, "The owner allows the browser once").
- **A browser is asked for before its first launch, never tried inside the sandbox first**: every command that starts a
  browser (the hosted proof, a local check of a page, a seed's browser tests, a script of your own, which is the track
  `["run","node","<its path from the folder holding .rer>"]`, its paths checked to exist first) runs as a track of that one `node .rer/walk/check.mjs` (a walker's own
  `walk.mjs` or `test-form.mjs` command likewise), and its first run is already the approved one. A browser started inside an agent's sandbox dies at start-up (`bootstrap_check_in` permission
  denied, "Target page, context or browser has been closed", `kill EPERM`), and inside the Codex sandbox `check.mjs`,
  `walk.mjs` and `test-form.mjs` start none and say so. Codex: run it as its own escalated command, `sandbox_permissions:
  "require_escalated"`, a one-sentence `justification` ("opens a browser to check the page as a person sees it") and a
  `prefix_rule` of `["node", ".rer/walk/check.mjs"]`, the folder holding that `.rer` in `workdir`, nothing wrapped around it. Claude Code: its
  permission prompt for that command is the ask, answered "Yes, and don't ask again"; where its Bash sandbox is on, the run
  takes the Bash tool's sandbox override, never a `sandbox-exec` of your own (macOS refuses a sandbox inside a sandbox).
  Only `node .rer/walk/walk.mjs --preflight` runs inside the sandbox: it starts no browser.
- **Keep investigations short**: one question per command, answered from files with the file tools; a long `cd … && …; …`
  chain is a new command every time, and no "don't ask again" covers it.
- **Codex**: run the refused command again with `sandbox_permissions: "require_escalated"`, a one-sentence `justification` (what
  it does and why the set-up needs it), and a `prefix_rule` that covers the commands of that kind still to come (`["rer",
  "business"]`, `["npx", "-y", "--cache", ".rer-home/npm", "@runeditrun/rer@VERSION"]` with the session's one VERSION written out), so he approves it once, not per command. Send that command on its own,
  starting with the prefix (the folder in `workdir`; no script, `cd`, `export` or `VAR=` in front), or Codex offers him only
  that one script and asks again next time. A shell script you wrote or changed is checked with `bash -n <file>` before you ask
  (`operating/record.md`, Hygiene), and each seed's stage is its own approved command, not one script for all.
- **Claude Code**: the permission prompt is the ask, and in its default mode it comes before most commands, so work the
  `check-access` "Asking through your agent" way: files read with Read and Grep, each command in its one stable form, one per stage. A command the
  sandbox refused runs again with the Bash tool's sandbox override, which shows him that prompt.
- **A sign-in mint the sandbox refused** (`rer signin` answering `signin-failed`): the same rule, one ask to run that exact command outside the sandbox, then the agent never ticks or presses the first-run screen that link lands on (its confirm and **Finish setup** are the owner's: `put-it-live` step 9), and the report names his way in as `<address>/signin` with his email.
- **A click on a page** (approve this computer, connect Cloudflare, a sign-up, a payment): the report's `need` carries `{words, action, page, default}`.
  Make it ready up to that click; keep working on everything that does not wait on it, and wait for it the way the guide
  says (`read_handover` again every 30 seconds). Not given when all else is done: `operating/record.md`, "Blocked on the owner".
- **A spent pairing** (the code was used, or the stored credential is missing): start one fresh `rer business connect --business
  ID --timeout 120` (never a shorter timeout) and ask for one Approve with its exact link. Never ask him to paste the prompt
  again or to retry. Exit 75 means still waiting: run it again, same code.

## Traps

- Probes stopped at steps a person does in a browser: the account itself, storage switched on, a workers.dev subdomain chosen, a mail domain verified. Try each by API first; only what the API refuses goes into the question.
- A deploy tool's messages may disagree about which permissions it needs. Prove with a real read of each resource kind the grant names (Workers, D1, R2, Queues, KV); a write is proved only by the deploy itself.
- The access reads `pending` while a piece is missing (the computer's deploy action, the Business's account, the Cloudflare connection it was made on); its gap names which. A new connection ends it and a new access (a new grant id) stands: read `hand_off` again rather than reuse an old id.
- `cloudflare_request` is the product's own bounded call: lists and deletions of Workers, D1, R2, KV and Queues resources and the account's subdomain, on a 60-second credential, answering counts and resource ids only; a list of Workers answered its count with `resources []`, so it never shows that a name is gone, and a removal's read-back is the removal's own line (`put-it-live`, Traps). Anything else needs `rer business run`.
- `creds` exit 125 means it refused and nothing ran: read the message (it names keys, never values). `rer business run` that cannot get a child says "Business command refused or its credential exchange failed …" and runs nothing. **Run grant commands one at a time**: two exchanges in the second the platform renews his Cloudflare authorisation race, and the loser is refused with that message. So a refusal while nothing else changed (pairing, account, access and connection as before) can be that race: run the same command again, alone, once; if it is refused again, it is a real refusal: read the access's state and gap, and report Cloudflare's own words ("When a key cannot be made"). The refused command's `Cloud credential cleanup: unconfirmed` means no child was issued, so there is nothing to clean up (`rer business cleanup <lease> --status` keeps answering `unconfirmed` for it); record the refusal and the re-run.
- Masking covers exact bytes on stdout and stderr only: never base64, URL-encode or write a value to a file.
- Never ask the owner for a value in a message; ask him to store it (`creds store NAME` at his own terminal) and check with `creds has NAME`. A cloud account has no value to store: it needs only his Connect Cloudflare.

## Done when

The session's first check passed; every grant in the hand-over is proved by a read-only call (a key through `creds run`, a cloud grant through `rer business`) or covered by an ask with the owner's exact click; `shared.md` "Grants" says which, and when.
