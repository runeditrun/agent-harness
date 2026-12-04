---
name: prove-it
description: Prove a tool where people meet it - signed out as a customer and signed in as the owner, at the tool's own address, at desktop and phone widths - with the shared walk script. Scripts and API reads support a proof; they never replace it.
---

# prove-it

**Goal**: you know, and can show, that a customer and the owner meet a working tool. **Why**: a green script on a tool
that opens empty has fooled everyone before.

## What to prove

- **Signed out, as a customer**, at 1440 and 390 wide: the company's own page, with its name and something to use,
  through to its submit on a local copy; on a live tool, walk to the submit and stop. Staff pages refuse.
- **Signed in as the owner**, through a separate proof sign-in, never the owner's own link: the company's name, each
  thing it relies on and the moved records, each on a page he can use.
- **What acts**: send a test from the tool's own page (an alert, a check turned red, an error) with outside channels off
  and a key of its own; watch it arrive where the owner would look; resolve and remove it there.
- **The change asked for**, on the surface it was asked for, at both widths.
- **Mail**: open the message itself in the test inbox and read its sender, recipient and subject there; an inbox list or
  a relay's "handed on" is not proof ("sent, receipt not confirmed"). Never send a proof mail to the owner's address.
- **Domain and sender**: read back the successful `business.domain.prove` result, the installed sender and any
  required postal address after setup. The agent completes these steps through its standing access.
- **Error tracking**: create the project and send a tagged TEST event yourself with outbound actions off. Read it on
  the signed-in issues page. This proves the tracker is usable. Installing the SDK is the next company change if
  source access has yet to arrive; where it exists, install and prove the integration yourself.
- **After a deploy**: `rer smoke --environment production --company-name "<name>" --json`; `ok:false` is a failure.

## The walk script

`node walk.mjs --from <test package> --base <address> --pages <file>` from this folder, with the seed's installed
Playwright; `--link-file <0600 file>` or `--state <saved session>` walks signed in. Each pages line is a path, then `|`
and each text the page must show; `press <role> "<name>"` opens a control first, `in <role>` scopes what follows. It
walks 1440 and 390, prints statuses and missing texts only, never a link, and exits 1 when anything is missing.
`--preflight` checks the browsers first; `--time-zone` reads dates as the company does; `test-form.mjs` fills a form
with a key a page reveals, without the key reaching your script.

## Rules

- A failing check stands: never loosen it or rewrite it to pass. A faulty check keeps its result on record, and its
  correction, never looser than what was asked, runs beside it.
- A page that times out on a busy computer is "not judged (load)", walked again with a longer `--timeout`. Proof
  sign-ins live in 0600 files, deleted after; screenshots only of pages without a customer's personal data.

## Done when

Record each check with its time and address in the runbook. In `session.report --tools`, set `open: true` only
when the person can use the live tool for its job and required checks pass. Include `checked_at` and `answered: true` for a successful live
check. For a blocked tool, report `open: false` and name the missing proofs in `unproved`. Continue every step you can do yourself.
