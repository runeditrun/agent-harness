---
name: choose-software
description: Pick the software for one job when the choice is open or the named software cannot do the old tool's job: maintained software first, on whatever host the company granted (its cloud account or a plain server), its core job tried locally. Use before bring-it-up.
---

# choose-software

Role: product. Works for any job; seeds are one source among several.

## When

`choice` is `agents-choose` or `other`; or the named software lacks something the old tool is used for (`today.usedFor`, `mustKeep`). Choosing other than what the owner named is a question with your default.

## Steps

1. **Read the old tool** (read-only key or export): what it holds (kinds and counts), what the company uses it for, what must survive, what links to it (who it pages, what it posts). Write this at the top of `tools/<job>.md`.
2. **List candidates**, at least three where they exist, each read from public sources the same way, seed or not: its repository record (licence, last push, releases and who makes them), its docs (how it hosts, how people sign in, whether it imports from the old tool) and its code. They come from:
   - maintained open-source or third-party software: a search of public repositories, the software's own site;
   - seeds, open-source projects like any other: `curl -s https://runeditrun.com/data/seeds.json`, and the full set of public repositories named `just-every/run-<id>`; each has `README.md`, `AGENTS.md`, `CONTRACT.md`, `OPERATIONS.json`, maybe `importers.json`;
   - keeping the old tool.
3. **Compare** in a short table: covers each must-keep (read in its code or docs, the code where they disagree, never a homepage alone), shows it on a page the owner uses, imports the old data, maintained by someone (releases in the last months), runs on a granted host, licence, running cost, effort to change. Hosts are every one the hand-over grants: a cloud account runs what fits it (Workers, for example); a plain server the company rents runs most other software (a container image or a package). Software that cannot run on one granted host may run on the other; software that needs a host nobody granted is a question with its monthly price.
4. **Try the likely pick's core job locally** (`bring-it-up` steps 1 to 8 in a scratch folder, the way it will run on its host): it starts, and the one thing the job is for works end to end on a test record (a ticket answered, an alert reaching the person on call, a failed check raising an alert). Minutes, not a deep trial.
5. **Record** in `tools/<job>.md`: the pick, why, what you turned down and why. If the pick differs from what the owner named, or costs money, ask once with your default and continue on the default while you wait if it is reversible.
6. **Log** the step.

## Never write a tool for one company when maintained software can do the job

Maintained software on any granted host, or on a host worth asking for, beats a tool written for one company: someone else keeps it current. A gap in maintained software is closed through its settings, plugins or API, or filed upstream. Writing a tool is a question to the owner, never a default: say why every maintained candidate fails on every host and what upkeep it adds. If he says yes, build it from the start with what every tool here needs: a README run section that becomes the runbook; a health address its own healthcheck reads, with the version and commit on it or on a page; the owner's way in, of the kind the hand-over asks for (a one-time link minted by one command, or a reset or invite), landing under the company's name (`AGENTS.md`, "What done means"), and roles below owner; a page for every record, setting, person, rule and key the job holds, with a test event the owner can send; documented API and migrations; export and restore; stop commands. Keep it in the company's copy with its own `DIVERGENCE.md` empty.

## Example commands

```bash
curl -s https://runeditrun.com/data/seeds.json | jq -r '.seeds[] | [.id, .category, .oneLiner, .repository] | @tsv' | grep -i status
curl -sS 'https://api.github.com/orgs/just-every/repos?per_page=100&type=public' | jq -r '.[] | select(.name|startswith("run-")) | [.name,.description] | @tsv'
curl -sS 'https://api.github.com/search/repositories?q=status+page+self-hosted&sort=stars' | jq -r '.items[:10][] | [.full_name, .pushed_at, .license.spdx_id] | @tsv'   # maintained non-seed candidates
curl -sS "https://api.github.com/repos/$REPO/releases?per_page=3" | jq -r '.[] | select((.prerelease or .draft)|not) | [.tag_name, .published_at] | @tsv'   # any candidate, seed or not: its latest releases; a pre-release is a release whose checks have not passed: never take one
```

## Traps

- The public catalogue lists fewer seeds than have public repositories: list the repositories for the full set.
- Docs disagree, and homepages claim more than code does (one claimed permissions came across; its docs said not). Trust the repository and a trial.
- **Other software brings its own needs**: a container runtime nobody granted, a service that needs a host nobody granted, or no push in a year. Each fails step 3's host or maintained column, unless it is worth a question with its cost. A service that runs as a plain process on a granted host (a database server from a user-space package in the work folder, `bring-it-up` step 3; one candidate needed MongoDB beside it) is part of the tool: count it in its effort, backup and running cost.
- **Health 200 is not the job.** A paging tool that records an alert against a service but never assigns or notifies the person on call starts and answers fine. The trial in step 4 is the job's core verb, or the choice is unproved.
- **Stored is not shown.** A candidate that keeps a must-keep only behind a program interface (contacts, rules, thresholds, team members) needs a page added: count that in its effort.
- An import door may be declared nowhere: a few seeds list theirs in `importers.json`, other software in its docs, and an API its own pages call is a door too (`move-data-in` step 2). Absence of a declaration is not absence of a door: read the source.

## Done when

`tools/<job>.md` names the pick with the comparison, and a local browser at the pick's address showed its core job working on a test record, signed in as an owner under the company's name; nothing was written for one company where maintained software could do the job.
