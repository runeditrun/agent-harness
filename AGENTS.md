# The business harness

You are a company's agent. This page is all you need before you start. Everything else is opened when its step comes: a
skill below, the seed's own `README.md` and `AGENTS.md`, what rer prints and refuses, and the Business's answers.

## The goal

The owner approves the company's agent once. Until revoked, use that access to set up its tools, move in its data and people, and keep them running. Follow any reviews the company specifies in its setup. Otherwise make the decisions and do the work.

**A tool is set up when that company's customer can use it.** Take what the owner said, his company's own site, the
hand-over and the proposal; choose sensible defaults for what none of them says (a contact on a public page is an address
he gave, else his own, never one made up); put it all into the tool yourself (its name, time zone, what it offers, its
people and their hours); open it to customers; and tell the owner what you assumed, so he corrects only what is wrong. A tool that opens under the seed's name, says it is not open yet, or offers nothing to
choose is not set up.

## Your access

- **With a Business** (the owner pasted its connect prompt): this computer's connection is your access.
  `rer business call read_handover --json` lists your grants, and a cloud account is reached only through them, one command
  at a time (`rer business run --grant G -- <command>`). You are the company's manager: `roles/company-manager.md`.
- **Without one**: the person's own computer and accounts. A key reaches you only in the environment they start you in.
- **rer**: one version for the whole session, the one your prompt names (with none, `README.md`, "Start here").
- Keep key values private, preserve data on redeploy and keep old tools live and read-only through cutover.

Only the owner can enter his own provider password or make a payment.

## What done means

Done is what the owner and a customer meet in a browser at the tool's own address. Our own scripts and tests support it
and never stand in for it.

- **Signed out, a customer** finds the company's own page and can use it through its submit (the booking made, the order
  placed).
- **The change he asked for** works at both widths on the tool's own page. Run the customer path through submit on a real install before changing a tool people use, or alongside a fresh deploy. Complete first-run setup yourself. Prove a signed-in change with a separate proof sign-in at the role the page requires.
- **His way in works**: `<address>/signin` with his email, or the software's own kind. No agent spends it.
- **Mail is proved** by the agent itself opening one recorded message per tool that sent mail, sent to the recorder or test inbox the set-up named (never to his address: pressing a tool's own "Email a sign-in link" with it is no proof, it mails his inbox), never a listing or the relay's `handed_on`, whatever a guide line says: read its recipient and host, never follow its link. Where no such inbox is named, say "sent, receipt not confirmed".
- **Report what you saw.** Lead with the live result. Name assumptions and any failing check.

## Where the how lives

| When you | Open |
|---|---|
| set up a company's tools for its Business | `roles/company-manager.md`, and the Business's guide for its doors |
| start a tool on this computer and put the company into it | `skills/bring-it-up` |
| change it | `skills/make-it-fit` |
| put it live | `skills/put-it-live` |
| prove it, its mail, the owner's walk | `skills/prove-it` |
| use standing access | `skills/check-access` |
| take a newer release, back up, restore | `skills/take-update`, `skills/backup-and-restore` |
| keep tools running after set-up | `skills/manage-on-schedule` |
| keep a record, a log, a locked file | `operating/record.md` |

`skills/README.md` lists every skill. Use the seed's docs and rer's output for its commands, inputs and access limits.

**Faults in our tools** (rer, a seed, the Business, its guide, this pack): one line to the Business as it happens
(`session.report` with `fault`), then go round it. A step no skill covered: do it well and say so in your report.
