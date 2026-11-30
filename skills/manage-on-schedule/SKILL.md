---
name: manage-on-schedule
description: The manager's pass as a scheduled job the company's own agent runs anywhere (its owner's computer by cron or launchd, or a scheduled workflow in the company's own repository): each tool's health and version, its newest release and that release's journeys verdict, the update taken only when green and with a restore point, the backup, and one report to the Business in plain words. Use to run a pass when nothing else wakes the manager, and once to set the schedule up.
---

# manage-on-schedule

Role: manager (`roles/manager.md`), one pass for every live tool of the company. For a tool deployed with rer, the Business's guide for agents ("Managing a tool after set-up") gives the exact commands for the release, the restore point, the undo and the backup; this page says when and in what order. It needs nothing but this pack, the company's folder, the computer's connection to its Business and the agent's own model sign-in. The templates beside this page run it: `run-pass.sh` (one pass), `launchd.plist` (a Mac), the cron line below, `manager-pass.yml` (a scheduled GitHub Actions workflow).

## What a pass is given

- **The company's folder**, which the schedule runs in: `pack/` (this pack's public files, at a release), `record/` (the record, `AGENTS.md` "The record": `tools/<job>.md` per tool, `log.jsonl`, `incidents/`), `work/` (scratch and restore points; the tools' checkouts here or wherever the set-up left them, named in each runbook) and `passes/` (one log per pass, written by the runner). Its `pass.env` holds settings only, never a value of a key: `RER_BUSINESS_STATE_DIR`, `npm_config_cache` and, where rer keeps the computer's credential in a folder rather than the system's store, `RER_BUSINESS_CREDENTIAL_DIR`, each as the computer's connection was made with, and `PATH` where rer, node or the agent's command live outside the scheduler's short one (`PATH=$HOME/.local/bin:$PATH`).
- **This computer's connection to the company's Business** (`rer business connect`, the Business's guide for agents), approved by the owner with read and deploy. That approval is the pass's only access: the Business tools through `rer business call`, the cloud account through its standing access (`rer business run --grant`), GitHub through a grant he approved. No provider login on the computer, no pasted token.
- **The agent's own model sign-in**: Claude Code or Codex signed in on the computer, or, on a hosted runner, one repository secret the owner set himself.

## One pass

1. **Is the Business there and open?** `rer business call read_handover --json`. `stopped` true: log one line and end, nothing else (Stop is his). Read `grants`: a grant that stands (`hand_off`) lets the pass deploy; a missing or pending one leaves every read below and holds every change, and the report says so in his words.
2. **Report `started`** under a session name you keep for the whole pass, `manager-<UTC date>T<hour>`: `rer business call session.report --session "$S" --state started --words "<what this pass looks at>" --json`. One plain sentence; never a key, link, code, path or id.
3. **Read the record**: each `tools/<job>.md` (its `Health:` line, its address, `## Source and commit` with the repository and the tag live, its deploy, its stores and Known faults), the log lines since the last pass, open questions. A live tool with no runbook gets one first, from what its set-up left in the company's folder (its checkout and tag, the deploy tool's own records such as `.rer/deploy/<environment>.json`, its `/health`), logged `improvised` with `missing` and `skillEdit`.
4. **Each tool from outside** (`watch` steps 2 to 6): its `/health` signed out, twice a minute apart before calling it down, and the version and commit it names against the runbook's. Down is `incident`, worked before anything below, and holds that tool's update.
5. **Each tool's newest release**: the upstream repository's latest published release (no draft, no pre-release), read with no token. Newer than live: read its notes (migrations, settings, its upgrading and rollback lines) and its **journeys verdict**, the workflow runs at the commit its tag names:
   - **green**: there is at least one run, every run there has completed and concluded `success`, and one of them is the run started for the release itself (event `workflow_dispatch`);
   - **pending**: a run there has not completed, or none has started: the release waits for the next pass;
   - **red**: any run there concluded otherwise (`failure`, `cancelled`, `timed_out`, `action_required`): it is not taken, and the report names the release and the verdict.
   A release whose repository runs no workflows has no verdict: its notes' own checks are read, and the owner decides whether such releases are taken (one `need`, default not taken).
6. **Take it only when** it is green, the tool answers 200, the account's daily usage is under 70% of each limit (`costs` step 2), and no runbook line holds it. Then `take-update`, one tool after another: the restore point first (`backup-and-restore` step 2) with its id in the log before the change, the roll-out under the grant, `/health` read back naming the new version and `/` from outside, and the rollback (`take-update` step 7) when either fails. A change customers would see and his policy reserves is one `need` with your default, not a roll-out. A tool in use gets the notice and the watch (`roles/manager.md`); the pass waits them out inside itself.
7. **The backup due** (`backup-and-restore` step 3): the scheduled copy where point-in-time restore does not cover the company's window, recorded in the runbook.
8. **Report and record.** `working` after each step that changed something. The last report is `finished` when every tool answers and nothing of his is open, else `stopped` with one `need` (raised once: read `sessions` in `read_handover` and the record first). It carries `--tools @<0600 file>`: every tool with `name`, `product`, `address`, `checked_at` (now) and `answered` (true only for a 200 from `/health`), never a `sign_in`; delete the file after. Its words name each tool's live version, what was taken or why not, and the restore point kept, e.g. "Status page 0.5.42 to 0.5.43 after its journeys passed, restore point kept; all three tools answer." Then a log line per step in `record/log.jsonl` (agent `manager`, skill `manage-on-schedule` or the skill used), the runbooks where anything changed (`take-update` step 8), and the record committed.
9. **End** with every process you started stopped by its PID. A quiet pass is one log line and one `finished` report.

## Schedule it

Installing a schedule changes the owner's computer or repository: done once, on his yes, by these steps. A pass never changes its own schedule, and the schedule's owner is whoever installed it. Once a day at a quiet hour is the default; one pass at a time (the runner's lock). A security fix found by any pass is taken in that pass when green.

**On the owner's computer, with Claude Code or Codex.** Put the pack at `<company>/pack` (a clone of this pack at a release), write `pass.env`, and run one pass by hand first, as the pass's own OS user (below): `bash <company>/pack/skills/manage-on-schedule/run-pass.sh <company> claude` (or `codex`). Then:
- macOS: create an OS user for the pass with no other logins or keys, put `<company>` in its home and sign the agent in there; copy `launchd.plist` to `/Library/LaunchDaemons/<label>.plist` with its placeholders filled (its `UserName` is that user), then `sudo launchctl bootstrap system <that file>`. Stop it with `sudo launchctl bootout system/<label>`.
- Linux or any cron: as that pass user, `crontab -e`, one line: `15 6 * * * /bin/bash /path/to/company/pack/skills/manage-on-schedule/run-pass.sh /path/to/company claude`. cron starts with a short `PATH`: put the folders of `node`, `npx` and the agent's command in `PATH=` at the top of the crontab.
The computer must be awake at that hour (macOS runs a missed launchd job at the next wake; cron does not).

**In the company's own GitHub repository** (the record's repository). `manager-pass.yml` goes in `.github/workflows/`. The runner is its own computer to the Business, connected once and approved by the owner like any other:
1. On the owner's computer, in a new empty 0700 folder `<f>`: `RER_BUSINESS_STATE_DIR=<f>/state RER_BUSINESS_CREDENTIAL_DIR=<f>/credentials rer business connect --business <id>`, approved in his browser with read and deploy. Business › Computers then lists it; disconnecting it there ends the workflow's access.
2. `tar -C <f> -c state credentials | base64 | gh secret set RER_BUSINESS_COMPUTER --repo <org>/<repo>`: the credential goes from rer's files into the repository's secrets by a pipe, never shown. Then delete `<f>`.
3. The model's sign-in, set by the owner in the repository's secrets: `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`) for Claude Code, or `OPENAI_API_KEY` for Codex.
4. Run it once from the Actions tab (Run workflow) and read its report on the Business's Setup page.
The computer's credential ends after 30 idle days; a daily pass keeps it in use.

## Traps

- **A scheduled agent has nobody to answer its prompts**: the runner starts it with prompts off (`--permission-mode bypassPermissions`, `codex exec --sandbox danger-full-access`), so the folder it runs in, its OS user and the computer's connection are its whole reach. Run it as its own OS user, or on a runner, where the owner's other logins are not in reach.
- **Two passes at once** race on the record and the roll-out: the runner's lock (`passes/.lock`) ends the second at once. A lock left by a crashed pass is removed by hand after reading `passes/` for the pass that held it.
- **A pass is not a set-up.** It makes only the changes its steps name (an incident's fix, a green release, the backup). What the set-up left undone (a setting off, a sender not asked for, a step skipped) and a tool the Business lists with no runbook and no checkout in the company's folder are reported once, as found, with your default, and go to the owner or strategy as a proposal; the pass does not finish them. A second change costs a second notice and watch and can outlast the schedule's window.
- **Pending is not red.** A journeys run that has not finished is read again next pass; never take a release on a partial verdict, and never re-run a seed's workflows yourself.
- **The words are his.** A report that reads like a log (ids, versions without names, paths) is rewritten as one plain sentence before it is sent.

## Done when

The Business's Setup page, in the owner's browser, shows this pass's reports in plain words, ending `finished` or `stopped` with one need; its Tools page lists every tool with this pass's check; each tool's address answers at the version the record names (the new one where a green release was taken, the recorded one after a rollback); and the record holds the pass's log lines and each restore point taken.
