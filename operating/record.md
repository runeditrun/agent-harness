# The record

Agents forget between sessions; the record does not. Every session starts by reading it and ends by writing it. A git
folder `record/` in the company's folder, beside the tools' checkouts: pushed to a private repository in the
company's own organisation when it gave a code grant, otherwise local. Use `operations/` if that is the company's record. Keep evidence in `evidence/` outside it. No key value is ever in either.

| File | Holds | Written by |
|---|---|---|
| `AGENTS.md` | standing answers and decisions, dated, in the person's own words; they outrank this pack | the company manager |
| `tools/<job>.md` | the tool's runbook | whoever set it up, then its manager and specialist |
| `log.jsonl` | one line per step or act | every agent |
| `incidents/<date>-<slug>.md` | what happened, with real times | the company manager |
| `handover.json` | local company rules and choices; use `read_handover` for the Business | the person's side |

**A runbook** holds what the next agent needs without rediscovering it: address and health check; software, source and
commit (`started from <tag> <sha>` for a seed); where it runs and every resource; how to start, deploy, roll back, back
up, restore and mint a sign-in; the owner's way in (command, file, lifetime); people and roles; the cron and why;
outside effects (mail, webhooks) and whether they are on; the old tool; the specialist's cursor and notes; known faults.

**A log line**: `{"t","agent","job","skill","step","minutes","improvised","missing","did","skillEdit"}`, each text field
passed to `jq` as its own `--arg`. `t` is read from the clock (`date -u +%FT%TZ`), never estimated. A step no skill
covered is `improvised: true`, with `missing` (what nothing said) and `skillEdit` (the pack change that would have).

**With others**: several agents write at once. Create a file only if it is absent, never write over a file you have not
read, otherwise edit your own section. Read the record again before anything done in a person's name (a sign-in, a
password set): an answer that changed who may do it stops the step.

**Faults in software** go to its repository (an issue or pull request where the company's grant reaches it, else drafted
in the runbook), and in Run Edit Run's tools also to the Business (`session.report --fault`), never as an identity the
company did not give you.

**handover.json** holds local standing rules even with a Business. Without one it also holds `company` (name, domains,
country, timeZone, people with roles), `jobs` (each with the tool used `today`, the `software` chosen, `mustKeep` in their words, `dataFrom`), `rules` (`spendCapMonthlyUSD`,
`ownerOnly` in their words) and `notes` kept whole. A later version is worked from its difference; record what you
assumed for a missing field.
