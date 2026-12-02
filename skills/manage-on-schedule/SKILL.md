---
name: manage-on-schedule
description: Run the daily manager pass over every company tool, by hand or on a schedule. Check health, releases and backups, work incidents and report to the owner.
---

# manage-on-schedule

Role: manager (`roles/manager.md`). Use each tool's runbook for its commands and the Business guide's "Managing a tool after set-up" for rer deployments. Without a Business, run the pass by hand from the company's record. The scheduled runner needs a paired Business.

## What the scheduled runner is given

- **The company's folder**, which the schedule runs in: `pack/` (this pack's public files, at a release), `record/` (the record, `operating/record.md`: `tools/<job>.md` per tool, `log.jsonl`, `incidents/`), `work/` (scratch and restore points; the tools' checkouts here or wherever the set-up left them, named in each runbook) and `passes/` (one log per pass, written by the runner). Its `pass.env` holds settings only, never a value of a key: `RER_BUSINESS_STATE_DIR`, `npm_config_cache` and, where rer keeps the computer's credential in a folder rather than the system's store, `RER_BUSINESS_CREDENTIAL_DIR`, each as the computer's connection was made with, and `PATH` where rer, node or the agent's command live outside the scheduler's short one, naming only folders root owns (`PATH=/usr/local/bin:$PATH`): the owner installs them there, never in the pass user's home, where a pass could replace them. The folder, `pack/` and `pass.env` are the owner's: owned by root at every level and not writable by the pass's OS user (only `record/`, `work/` and `passes/` are the pass's), so the pass's own agent cannot change the runner, its settings or the pack it reads; what it can still change between passes is its own home (the agent's sign-in and settings), which holds no other logins or keys. `run-pass.sh` refuses to start otherwise.
- **This computer's connection to the company's Business** (`rer business connect`, the Business's guide for agents), approved by the owner with read and deploy. That approval is the pass's only access: the Business tools through `rer business call`, the cloud account through its standing access (`rer business run --grant`), GitHub through a grant he approved. No provider login on the computer, no pasted token.
- **The agent's own model sign-in**: Claude Code or Codex signed in on the computer, or, on a hosted runner, one repository secret the owner set himself.

## One pass

1. **Read the hand-over.** With a Business, run `rer business call read_handover --json`. If it fails or `stopped` is true, log why and end. Continue reads but hold cloud changes that lack their approved `hand_off` and report the gap. Without a Business, use the given hand-over or owner's request (`operating/record.md`).
2. **Report started.** Keep one session for the pass (`S=manager-$(date -u +%Y%m%dT%H%M%SZ)`). With a Business, use `rer business call session.report --session "$S" --state started --words "<what this pass looks at>" --json`. Otherwise append reports to `$S.jsonl` in the company's record. Follow `check-access` for Business report words and needs.
3. **Read the record.** Read the owner's decisions, each tool's runbook, log lines since the last pass and open questions. Fill a missing runbook from verified setup records if available, logging `improvised` with `missing` and `skillEdit`.
4. **Watch every tool** (`watch` steps 2–6). Use the runbook's health and customer checks throughout the pass. Recheck failures a minute later, reading other tools meanwhile. Work confirmed failures and lost must-keeps through `incident` first and hold that tool's update. Use the recorded start block for a local restart.
5. **Check the latest published stable release** at the runbook's source, without a token. If newer than live, read its migrations, settings, upgrade and rollback notes. Resolve the published tag to its commit and read the workflow runs there (on GitHub, Releases and Actions).
   - **Green** requires the publisher's own release run (for journeys, `workflow_dispatch`) and every run at that commit completed with `success`.
   - **Red** means any completed run concluded otherwise. Hold it and name the release and verdict in the report.
   - **Pending** covers the rest, including a missing release run. Check again next pass.

   If publication or workflow evidence is unavailable, record what you verified and hold the update. A Git tag alone proves neither. If the repository runs no workflows, read the notes' checks and ask once, default hold. Leave upstream runs to the maintainer.
6. **Take a green release** at its verified commit when the tool is healthy, no runbook hold applies and, for cloud tools, usage is under half of each daily plan limit (`costs` step 2). Follow `take-update` one tool at a time, with its restore point logged before any change. Use the runbook's update under the applicable access and on failure follow `take-update` step 7. Keep the notice and watch for a tool in use (`roles/manager.md`). A customer-visible change his policy reserves waits on his answer.
7. **Take backups due.** Follow `backup-and-restore` step 3 for the company's recovery window, including a verified stopped-state copy where a local export fails. Record the restore point's path or id in the runbook.
8. **Report and record.** Report `working` after each change. Use `finished` when there are no unresolved failures or owner decisions, otherwise `stopped` with the outstanding problem. Check the record and Business sessions before raising one `need` with your default. Summarize in words and record each tool's version, changes, holds and restore points. Include every tool's `name`, `product`, `address`, `checked_at` (actual check time) and `answered` (recorded health check passed). Carry forward `"sign_in_door": true` from its `reported.json` row and omit `sign_in`. Include `open` per `check-access` when the schema (`rer business tools --json`) supports it, and only ask for setup still undone. Send accepted rows as `--tools @<0600 file>`, delete the file and record reporting limits. Keep any unsent rows in the local report. Update `log.jsonl` and affected runbooks, then commit the record.
9. **End** temporary checks by their PIDs. Leave a recovered company tool running. A quiet pass takes one log line and one final report.

## Schedule it

Installing a schedule changes the owner's computer or repository, so it is his optional extra, never part of a set-up: the set-up ends finished without it, and its last report offers it once (`roles/company-manager.md`, "Done when"), never as a `need` or a pending decision. When he asks for it, it is done once by these steps. A pass never changes its own schedule, and the schedule's owner is whoever installed it. Once a day at a quiet hour is the default; one pass at a time (the runner's lock). A security fix found by any pass is taken in that pass when green.

**On the owner's computer, with Claude Code or Codex.** Create an OS user for the pass with no other logins or keys, and sign the agent in there. Make `<company>` outside its home, in a folder root owns at every level (e.g. `/opt/<company>`): `sudo mkdir -p <company>/record <company>/work <company>/passes && sudo chown -R <pass user> <company>/record <company>/work <company>/passes`. Put the pack at `<company>/pack` (a clone of this pack at a release) and write `<company>/pass.env`, then give both to root: `sudo chown -R root <company>/pack <company>/pass.env && sudo chmod -R go-w,a+rX <company>/pack <company>/pass.env` (a newer pack is pulled the same way, with `sudo`). `sudo` asks for his password in a terminal, which your agent's shell cannot type: give him the filled `sudo` steps as one block to paste into Terminal, and do the rest yourself. The separate user and the root-owned folder stay even on a computer only he uses: the pass runs with prompts off, and they are what keeps it from his own logins and from rewriting its own runner (Traps). Run one pass by hand first, as that user: `sudo -H -u <pass user> bash <company>/pack/skills/manage-on-schedule/run-pass.sh <company> claude` (or `codex`). Then:
- macOS: copy `launchd.plist` to `/Library/LaunchDaemons/<label>.plist` with its placeholders filled (its `UserName` is that user), then `sudo launchctl bootstrap system <that file>`. Stop it with `sudo launchctl bootout system/<label>`.
- Linux or any cron: as root, a system crontab line with the user field (on Linux the file `/etc/cron.d/<label>`, root's, mode 644): `15 6 * * * <pass user> /bin/bash <company>/pack/skills/manage-on-schedule/run-pass.sh <company> claude`. cron starts with a short `PATH`: put `PATH=` at the top of that file, naming only folders root owns. Never the pass user's own crontab: a pass could rewrite it.
The computer must be awake at that hour (macOS runs a missed launchd job at the next wake; cron does not).

**In the company's own GitHub repository** (the record's repository). `manager-pass.yml` goes in `.github/workflows/`. The runner is its own computer to the Business, connected once and approved by the owner like any other:
1. On the owner's computer, in a new empty 0700 folder `<f>`: `RER_BUSINESS_STATE_DIR=<f>/state RER_BUSINESS_CREDENTIAL_DIR=<f>/credentials rer business connect --business <id>`, approved in his browser with read and deploy. Business › Computers then lists it; disconnecting it there ends the workflow's access.
2. `tar -C <f> -c state credentials | base64 | gh secret set RER_BUSINESS_COMPUTER --repo <org>/<repo>`: the credential goes from rer's files into the repository's secrets by a pipe, never shown. Then delete `<f>`.
3. The model's sign-in, set by the owner in the repository's secrets: `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`) for Claude Code, or `OPENAI_API_KEY` for Codex.
4. Run it once from the Actions tab (Run workflow) and read its report on the Business's Setup page.
The computer's credential ends after 30 idle days; a daily pass keeps it in use.

## Traps

- **The agent's version on the computer is not pinned by this pack**: the owner installs it where root owns it and turns its self-update off where it has one; the workflow pins it.
- **A scheduled agent has nobody to answer its prompts**: the runner starts it with prompts off (`--permission-mode bypassPermissions`, `codex exec --sandbox danger-full-access`), so the folder it runs in, its OS user and the computer's connection are its whole reach. Run it as its own OS user, or on a runner, where the owner's other logins are not in reach.
- **Two passes at once** race on the record and the roll-out: the runner's lock (`passes/.lock`) ends the second at once. A lock left by a crashed pass is removed by hand after reading `passes/` for the pass that held it.
- **A pass is not a set-up.** It makes only the changes its steps name (an incident's fix, a green release, the backup). What the set-up left undone (a setting off, a sender not asked for, a step skipped) and a tool the Business lists with no runbook and no checkout in the company's folder are reported once, as found, with your default, and go to the owner or strategy as a proposal; the pass does not finish them. A second change costs a second notice and watch and can outlast the schedule's window.
- **The words are his.** A report that reads like a log (ids, versions without names, paths) is rewritten as one plain sentence before it is sent.

## Done when

The owner's Business Setup and Tools pages, or the local record, show the final report and every tool's check. Each address answers at the recorded version or the report names the outstanding problem. The record holds the pass log and the references to its restore points.
