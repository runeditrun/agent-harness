# Agent harness

Instructions, roles and skills for a coding agent (Claude Code, Codex or another) that sets up and runs a company's software.
Take a seed (an open-source product from runeditrun.com, or any other software), fit it to the company, put it live in the company's own cloud account and keep it up.

## Start here

Find your case. Each path ends with the tool running. Open the one skill it names. You do not need the rest of the pack first.

**rer, one version per session.** Run rer as `npx -y --cache .rer-home/npm @runeditrun/rer@VERSION`, from this folder, with one VERSION for the whole session: the newest rer npm has listed for at least 10 minutes. As manager or when working on your own, run this exact command first to set VERSION: `VERSION=$(npm view --cache .rer-home/npm @runeditrun/rer time dist-tags --json | node -e 'const p=JSON.parse(require("fs").readFileSync(0)),t=p.time,l=t[p["dist-tags"].latest];console.log(Object.keys(t).filter(v=>/^\d+\.\d+\.\d+$/.test(v)&&t[v]<=l&&Date.now()-Date.parse(t[v])>=6e5).sort((a,b)=>t[a]<t[b]?-1:1).pop())'); echo VERSION=$VERSION`. Do not make your own query of npm (a hand-made one takes the newest version, which npm may have published minutes ago and cannot install yet). Use the selected number in every rer command (`@runeditrun/rer@$VERSION` where your shell keeps variables between commands; rer's own messages name it). Use this number in place of any `@runeditrun/rer@latest` in the prompt or guide. Helpers skip the VERSION step and use the number from their manager. VERSION is the rer that runs your commands, never a pin to write into a seed: inside a seed's checkout it runs that checkout's own pinned rer, and the seed's `@runeditrun/rer` in its `package.json` and lock is never edited by hand (by you, or a helper you brief), only moved by `skills/take-update` when a release moves it.

**A. You have a seed and an agent, and no Business.** Someone asked you to "set up run-uptime for Acme Plumbing".

1. Clone the seed into `run-<id>/`, check out the catalogue tag (or its commit if there is no tag), and verify `git rev-parse HEAD`
   against the catalogue commit before editing, as [make-it-fit step 1](skills/make-it-fit/SKILL.md#steps) shows. Resolve any mismatch
   before continuing. Prepare [the seed's rer home](skills/make-it-fit/SKILL.md#the-seeds-rer-home), then run `npx -y @runeditrun/rer@VERSION dev` from the checkout (VERSION as above) (Node 22+ and Git). Wait for `RER_READY`. `RER_OPEN` is the owner's sign-in link:
   give it to the person and keep it out of chat, logs and files.
2. Read the seed's own `README.md` and `AGENTS.md` in `run-<id>/`, and run `npx -y @runeditrun/rer@VERSION describe --json` there for setup, checks and deploy.
3. Put the company's name on it through the seed's setup or settings, and make the one change the company needs.
4. Deploy to the company's own Cloudflare account with `npx -y @runeditrun/rer@VERSION deploy --dry-run`, then `npx -y @runeditrun/rer@VERSION deploy`. The person's own
   `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` are in the environment they start you in, or they run the deploy themselves.
   Never ask them to paste a key to you.

Open next: [`skills/bring-it-up`](skills/bring-it-up/SKILL.md). Then [`make-it-fit`](skills/make-it-fit/SKILL.md) for the change and [`put-it-live`](skills/put-it-live/SKILL.md) for the deploy.

**B. You have a seed and a Business** (the owner pasted the connect prompt from their Business's Setup page).

You are the company's manager: [`roles/company-manager.md`](roles/company-manager.md). You own the outcome, every tool the owner
chose set up, working and kept working; the prompt's commands are your tools. Connect as the prompt says, read
`rer business call read_handover --json`, and start a helper per tool after setting VERSION. Write the number into every helper
brief and its rer commands, including checkout and install. Deploy only through `rer business run --grant <id> -- <command>`,
and report to the Business as each step ends (`session.report`). On a block, find the cause and fix it or go round it; ask the
owner only what only he can do, once, through your agent's own approval prompt.

Open next: [`roles/company-manager.md`](roles/company-manager.md), then the Business's guide, [app.runeditrun.com/agents/business.md](https://app.runeditrun.com/agents/business.md).

**C. You are asked to manage tools that already run.**

1. Find the checkout that deployed each tool (it holds `.rer/deploy/`) and the company's notes (`tools/<job>.md` if they exist).
2. Check each tool: `curl -sS https://<address>/health` answers 200 with the commit you expect.
3. Take a newer release only with a restore point first and a way to undo it. Back the data up. Report what you found.
4. Keep it going: schedule one pass a day with cron, launchd or a scheduled workflow, with `claude -p` or `codex exec`.

Open next: [`skills/manage-on-schedule`](skills/manage-on-schedule/SKILL.md). Its pass uses `watch`, `take-update` and `backup-and-restore`.

## The rest

- [`AGENTS.md`](AGENTS.md): the philosophy, what done means and the rules. Claude Code and Codex both read it ([`CLAUDE.md`](CLAUDE.md) points Claude Code to it).
- [`roles/`](roles): the company manager (the set-up session), strategy, product, business process and each tool's manager.
- [`skills/README.md`](skills/README.md): every skill. A skill is one page: open its `SKILL.md` and follow it.
- [`operating/sealed-sessions.md`](operating/sealed-sessions.md): how an operator running many companies' agents on one computer keeps each session sealed.

A seed is one choice among others. The pack's rules name no software. MIT licensed: see `LICENSE`.
