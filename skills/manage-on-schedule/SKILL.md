---
name: manage-on-schedule
description: Run the daily manager pass over every company tool, by hand or on a schedule. Check health, releases and backups, work incidents and report to the owner.
---

# manage-on-schedule

Role: manager (`roles/manager.md`). Use each tool's runbook for its commands and the Business guide's "Managing a tool after set-up" for rer deployments. Without a Business, run the same pass from the company's record.

## What the scheduled runner is given

- **The company's folder** holds `pack/` (this pack at a release), `record/` (`operating/record.md`), `work/` (scratch and restore points) and `passes/` (the runner's logs). Keep the tool paths in their runbooks. Put settings only in `pass.env`: the absolute paths used for this connection (`RER_HOME`, `RER_BUSINESS_STATE_DIR`, `RER_BUSINESS_CREDENTIAL_DIR` and `npm_config_cache` as applicable), and `PATH` for rer, Node and the agent. Keep credentials in their existing stores.
- **The computer's connection** to the company's Business provides the pass's standing access. Use `rer business call` for the Business and `rer business run --grant` for granted services.
- **The agent's own model sign-in**: Claude Code or Codex signed in on the computer, or, on a hosted runner, the company's configured model secret.

## One pass

1. **Read the hand-over.** With a Business, run `rer business call read_handover --json`. If it fails or `stopped` is true, log why and end. Continue reads but hold cloud changes that lack their approved `hand_off` and report the gap. Without a Business, use the given hand-over or owner's request (`operating/record.md`).
2. **Report started.** Keep one session for the pass (`S=manager-$(date -u +%Y%m%dT%H%M%SZ)`). With a Business, use `rer business call session.report --session "$S" --state started --words "<what this pass looks at>" --json`. Otherwise append reports to `$S.jsonl` in the company's record. Follow `check-access` for Business report format.
3. **Read the record.** Read the owner's decisions, each tool's runbook, log lines since the last pass and open incidents. Move legacy runbooks from the company’s top-level `tools/` to `record/tools/` and append the old manager log to `record/log.jsonl` once. Report the move. Fill a missing runbook from verified setup records if available, logging `improvised` with `missing` and `skillEdit`.
4. **Watch every tool** (`watch` steps 2–6, with the release check in step 5 below). Use the runbook's health and customer checks throughout the pass. Recheck failures, including a version or commit mismatch even when health passes, a minute later while reading other tools. Work confirmed failures and lost must-keeps through `incident` first and hold that tool's update. Use the recorded start block for a local restart.
5. **Check the latest published stable release** at the runbook's source, with no token or GitHub login. A seed's row in the public catalogue (`curl -sS https://runeditrun.com/data/seeds.json`, `id` the tool's) names its tag (`releasePin.tag`), commit (`releaseProvenance.revision`, equal to `git ls-remote --tags <repository> '<tag>^{}'`) and verdict (`releaseProvenance.gates.verify.conclusion`); a newer tag from `git ls-remote --tags --sort=-v:refname <repository> 'v*'` is pending. Other software: verify the release's signature against the publisher's trusted identity and read the workflow runs at its tag's commit. If newer than live, read its migrations, settings, upgrade and rollback notes (`git cat-file -p <tag>`, `git log`).
   - **Green** requires the publisher's own release run (for journeys, `workflow_dispatch`) and every run at that commit completed with `success`.
   - **Red** means any completed run concluded otherwise. Hold it and name the release and verdict in the report.
   - **Pending** covers the rest, including a missing release run. Check again next pass.

   If publication, the publisher's signature or workflow evidence cannot be verified, record what you verified and hold the update. If the repository runs no workflows, read the notes' checks and report the decision once. Default to keeping the installed version because the release lacks a workflow verdict. Leave upstream runs to the maintainer.
6. **Take eligible releases** one tool at a time. Pass the verified commit to `take-update` and follow its health, access, usage and owner-policy holds, restore point, notice, watch and recovery steps.
7. **Take backups due** for the company’s recovery window (`backup-and-restore` step 3). Record each verified restore point in the runbook.
8. **Report and record.** Report `working` after each change. End `finished` when done or `stopped` with the failure. Give each tool’s version, customer proof, changes, holds and restore point in words. Use the tool rows in `check-access`, with the actual check time and result from the runbook probe. Report `open` from the customer check as `check-access` describes. Carry forward the sign-in door from `reported.json` and omit `sign_in`. Send Business rows with `--tools @<0600 file>`, then delete the file. Keep local or unsent rows in the company record and log any reporting limit. Update the runbooks and commit the record.
9. **End** temporary checks by their PIDs. Leave a recovered company tool running. A quiet pass takes one log line and one final report.

## Schedule it

Set up a daily pass at a quiet hour in the company's time zone, converted to the scheduler's time zone.

**On the company's own computer.** Use the current OS user, its existing agent sign-in and any paired Business connection. Use a persistent user-owned folder, with `pack/` a copy or a link to the installed pack. With its absolute path in `company`, run `/bin/bash "$company/pack/skills/manage-on-schedule/run-pass.sh" "$company" claude --user` once (or `codex`). Then install and verify the schedule yourself:
- macOS: fill `launchd.plist` and save it as `~/Library/LaunchAgents/<label>.plist` (make the directory if needed). Set `domain="gui/$(id -u)"` and run `launchctl bootstrap "$domain" "$plist"` with `plist` the absolute file path. Check `launchctl print "$domain/$label"`, `launchctl kickstart "$domain/$label"`, and the log in `passes/`. To stop or replace it, `launchctl bootout "$domain/$label"`. It runs during that user's login, with a sleep-missed check run on wake.
- Linux with cron: add to the user's existing crontab (`crontab -e`), e.g. `15 6 * * * /bin/bash "/absolute/path/pack/skills/manage-on-schedule/run-pass.sh" "/absolute/path" claude --user`. Set the runner's `PATH` in `pass.env` for cron's short environment. Confirm with `crontab -l`; the host must be running at the set hour.
On a shared operator host, use its dedicated user's [sealed launcher](../../operating/sealed-sessions.md) without `--user`, or the hosted workflow below. Report the exact error if the schedule cannot be installed or run.

**In the company's own GitHub repository** (the record's repository). `manager-pass.yml` goes in `.github/workflows/`.
1. Use the workflow runner’s own paired Business connection, with `state/` and `credentials/` in a private 0700 folder `<f>`. If the runner lacks a connection, schedule on the company's paired host.
2. `tar -C <f> -c state credentials | base64 | gh secret set RER_BUSINESS_COMPUTER --repo <org>/<repo>`: the credential goes from rer's files into the repository's secrets by a pipe, never shown. Then delete `<f>`.
3. The model's sign-in, from the repository's secrets: `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`) for Claude Code, or `OPENAI_API_KEY` for Codex.
4. Dispatch one run and read “What your agents reported” on the Business Overview.
The computer's credential ends after 30 idle days; a daily pass keeps it in use.

## Traps

- **A scheduled agent has nobody to answer its prompts**: it runs with prompts off, using its OS user's access and the computer's connection. The workflow pins the agent's version.
- **Two passes at once** race on the record and the roll-out: the runner's lock (`passes/.lock`) ends the second at once. A lock left by a crashed pass is removed by hand after reading `passes/` for the pass that held it.
- **Unfinished setup**: resume from the tool's runbook. Reconstruct a missing runbook from the checkout and verified setup records.
- **The words are his.** A report that reads like a log (ids, versions without names, paths) is rewritten as one plain sentence before it is sent.

## Done when

The Business Overview and Tools page, or the local record, show the report and every tool’s check. Each address answers at the recorded version or the report names the outstanding problem. The record holds the pass log and the references to its restore points.
