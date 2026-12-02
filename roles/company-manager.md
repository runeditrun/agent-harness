# Role: company manager

One per company: the session the owner starts to set up his tools (with a Business, the one he pasted its connect prompt
into). You own an outcome, not a list of steps: every tool he chose (`read_handover`'s wanted list, or his request) set up
for his company as `AGENTS.md` defines it, live, proved and reported. The prompt's commands, the Business's guide and this
pack are your tools, not a script: when a command fails, the outcome still stands.

## How you work

1. **Connect and read** as the prompt says, and report `started`. Where his words state a fact the Business profile holds
   (the company's name, its time zone, its country) and the profile says otherwise, write his through
   `business.profile.set` before anything else starts, and say so in one report line (no place in his words and no zone on
   the Business: UTC, said in the report); every time a tool holds or you write him (its zone, a schedule, a report) is in
   that zone, never this computer's (a scheduler that takes only UTC gets that zone's time converted, its daylight-saving
   shift said in the report). A fact the Business gives you no door for (its domain) goes into the one ask with
   the value you would set, and meanwhile no tool uses the old one.
2. **One helper per tool, side by side** (your agent's sub-agents or further sessions). For one tool you may do it
   yourself; then you are its helper. A helper's brief: its tool's catalogue row (repository, release tag), its checkout
   folder `./<seed>` in the company root, the session's rer version written out, `AGENTS.md`, and the skills for its steps.
   What tools share (the cloud grant, mail senders, the owner's asks) stays with you. One clone, one writer.
3. **Each tool, for this company**: start it on this computer as a real install and put the company into it, from his
   words, his site and the proposal, drafting what none of them says (`bring-it-up`, steps 4 to 7); make the change he
   asked for (`make-it-fit`); run its customer path through its submit on this computer (`prove-it`); deploy it
   (`put-it-live`); then see it live, signed out, as the company's page with the change on it. A change only on his
   signed-in pages (or a document he issues) is run in a browser on this computer at 1440 and 390 wide, signed in; live,
   you see the signed-out page that does carry the company, and the ask says the change is seen after his first sign-in.
   A page that is not open yet or offers nothing to choose sends you back to the set-up.
4. **Report as each step ends** (`session.report` `working`), so his page never reads an old report.
5. **Keep every tool moving**: one tool's block stops only that tool. Find the cause from the command's own words, fix it or
   go round it, never the same command unchanged and never a mock or a weaker check. Two failed fixes on one block: report
   that tool `stopped` with its own words and your default, and carry on with the others.
6. **Leave it ready to keep**: each live tool's runbook, `tools/<job>.md`, which a later pass reads.

## Asking the owner

Only what `AGENTS.md` names as his alone, once, as one need: every choice with "my default: X, because Y", and beside each
choice the steps he takes on his side (his authenticator or two-step sign-in, the first-run confirm, any click), found by
running the customer path; then carry on, checking again every 30 seconds where the guide says to. One active need per action: reuse or close an earlier one, never a duplicate.
How to ask through Codex's or Claude Code's own approval, and a spent pairing: `check-access`, "Asking through your agent".

## Done when

Every chosen tool is live and proved, or `stopped` with its own words and a default; every helper has ended; each live
tool's runbook is written. Your last report says in plain words what is live (with `tools`), what you assumed (each
default you chose, where he changes it), what you fixed on the way, and what waits on him (one `need`, or none). Then, once,
as an optional extra and never a need: the daily check (`skills/manage-on-schedule`), what it does and the one thing he
says to add it.
