# Skills

Each skill is one page: when to use it, steps, example commands, the traps real agents met, and its own **Done when**, written as what the owner and a customer meet in a browser at the tool's address (`AGENTS.md`, "What done means"). Every skill works on any software; a seed's declarations (`rer describe --json`, `OPERATIONS.json`, `importers.json`) are a shortcut, never a requirement. When a step is not covered, do it well and log it with `improvised: true`, `missing` and the `skillEdit` you propose.

## Set-up

| Skill | Role | Does |
|---|---|---|
| [check-access](check-access/SKILL.md) | business process | the session's own access confirmed; every grant proved read-only; one question for the rest |
| [choose-software](choose-software/SKILL.md) | product | maintained software first, on the granted cloud or a plain server, its core job tried |
| [bring-it-up](bring-it-up/SKILL.md) | product | running on a machine, core job and the owner's way in proved, `tools/<job>.md` started |
| [make-it-fit](make-it-fit/SKILL.md) | product | the company's changes, sized first, each with a page, rehearsed on loaded data, in `DIVERGENCE.md` |
| [people-and-access](people-and-access/SKILL.md) | business process, product | owner, staff and operator accounts, least role, mail-off sign-in, joiners and leavers |
| [move-data-in](move-data-in/SKILL.md) | product | old data in through the app's door, meaning kept, seen on its pages, receipt of counts and ids |
| [put-it-live](put-it-live/SKILL.md) | product | hosted in the company's cloud account or on its server, at his address rule, read back, the owner's way in live |
| [address-and-mail](address-and-mail/SKILL.md) | business process | the company's domain on each app, TLS, sender SPF/DKIM/DMARC, mail proved |
| [cut-over](cut-over/SKILL.md) | product, business process | the switch customers see, on the owner's yes, with an undo |
| [prove-it](prove-it/SKILL.md) | walker (a session that did not build the tool); its walk script, everyone | the browser walkthrough as owner and as customer, with the one shared walk script |

## Managing

Used by the standing roles once a tool is live: `roles/manager.md` says how a pass runs and in what order these come.

| Skill | Role | Does |
|---|---|---|
| [manage-on-schedule](manage-on-schedule/SKILL.md) | manager | one pass the company's own agent runs on a schedule anywhere (cron, launchd, a scheduled workflow): health, the newest release taken only on a green journeys verdict with a restore point, the backup, one report to the Business |
| [watch](watch/SKILL.md) | manager; strategy for the summary | each pass: health and version, the owner's way in, the tool's own signals, must-keeps, access expiries, upkeep due |
| [incident](incident/SKILL.md) | manager, business process | confirm outside, reach who must know, smallest reversible fix, notice on the owner's yes, write what happened |
| [take-update](take-update/SKILL.md) | manager | an upstream release merged keeping `DIVERGENCE.md` and the data, tried on a copy, rolled out or back |
| [change-on-request](change-on-request/SKILL.md) | strategy, manager | a request restated in his words, done the tool's own way, proved as its person meets it, answered |
| [backup-and-restore](backup-and-restore/SKILL.md) | manager | restore point before every change, backups, a monthly restore test, a real restore |
| [costs](costs/SKILL.md) | business process | usage per tool against included usage and the cap (one read of the account's figures); a charge is a question first |
| [hand-off](hand-off/SKILL.md) | manager | a tool passed on with the record current, and every claim verified by the receiver |

## Next

| Skill | Role | Will do |
|---|---|---|
| propose-next | strategy | once a week, the next job to move, drawn from the owner's own words, for his yes or no |
