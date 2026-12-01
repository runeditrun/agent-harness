# Agent harness

Instructions, roles and skills for a coding agent (Claude Code, Codex or another) that sets up and runs a company's software.
Take a seed (an open-source product from runeditrun.com, or any other software), fit it to the company, put it live in the company's own cloud account and keep it up.

## Start here

Find your case. Each path ends with the tool running. Open the one skill it names. You do not need the rest of the pack first.

**A. You have a seed and an agent, and no Business.** Someone asked you to "set up run-uptime for Acme Plumbing".

1. Run it on this computer: `npx -y @runeditrun/rer dev just-every/run-<id>` (Node 22+ and Git). It clones the seed into `run-<id>/`,
   installs `rer` for this user (`~/.local/bin/rer`) and starts the app. Wait for `RER_READY`. `RER_OPEN` is the owner's sign-in link:
   give it to the person and keep it out of chat, logs and files.
2. Read the seed's own `README.md` and `AGENTS.md` in `run-<id>/`, and run `rer describe --json` there: setup, checks, deploy.
3. Put the company's name on it through the seed's setup or settings, and make the one change the company needs.
4. Deploy to the company's own Cloudflare account: `rer deploy --dry-run`, then `rer deploy`. The person's own
   `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` are in the environment they start you in, or they run the deploy themselves.
   Never ask them to paste a key to you.

Open next: [`skills/bring-it-up`](skills/bring-it-up/SKILL.md). Then [`make-it-fit`](skills/make-it-fit/SKILL.md) for the change and [`put-it-live`](skills/put-it-live/SKILL.md) for the deploy.

**B. You have a seed and a Business** (the owner pasted the connect prompt from their Business's Setup page).

1. Follow the prompt: `rer business connect`, then send the code it prints to the prompt's arrive address. The owner approves.
2. `rer business call read_handover --json`: the company, its people, what the owner chose to run, and your Cloudflare grant once they connect it.
3. Run each chosen seed locally as in A.1 to A.3, then deploy through the Business's standing access:
   `rer business run --grant <id> -- rer deploy --environment production --env-file <file> --non-interactive`. No key passes through you.
4. Report to the Business as each step ends: `rer business call session.report --session <name> --state working --words "<one sentence>"`,
   then `--state finished` with the tool's address.

Open next: the Business's guide, [app.runeditrun.com/agents/business.md](https://app.runeditrun.com/agents/business.md), then [`skills/put-it-live`](skills/put-it-live/SKILL.md).

**C. You are asked to manage tools that already run.**

1. Find the checkout that deployed each tool (it holds `.rer/deploy/`) and the company's notes (`tools/<job>.md` if they exist).
2. Check each tool: `curl -sS https://<address>/health` answers 200 with the commit you expect.
3. Take a newer release only with a restore point first and a way to undo it. Back the data up. Report what you found.
4. Keep it going: schedule one pass a day with cron, launchd or a scheduled workflow, with `claude -p` or `codex exec`.

Open next: [`skills/manage-on-schedule`](skills/manage-on-schedule/SKILL.md). Its pass uses `watch`, `take-update` and `backup-and-restore`.

## The rest

- [`AGENTS.md`](AGENTS.md): the philosophy, what done means and the rules. Claude Code and Codex both read it ([`CLAUDE.md`](CLAUDE.md) points Claude Code to it).
- [`roles/`](roles): strategy, product, business process and manager, for a company that runs several agents.
- [`skills/README.md`](skills/README.md): every skill. A skill is one page: open its `SKILL.md` and follow it.
- [`operating/sealed-sessions.md`](operating/sealed-sessions.md): how an operator running many companies' agents on one computer keeps each session sealed.

A seed is one choice among others. The pack's rules name no software. MIT licensed: see `LICENSE`.
