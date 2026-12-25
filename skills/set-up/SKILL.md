---
name: set-up
description: Set up a chosen tool, move the company's work onto it, and see its first real work through its door.
---

# Set up a tool

First give the company its memory if it has none: `record/` in the company folder, a private git repository
(`git init`), with the pages `pack/AGENTS.md` names. Write what set-up teaches you there; the first manager session
starts from it.

Tell the owner once, in a report: each session's full transcript, customers' messages it read included, stays on this
computer in the company folder's `passes/` and is deleted after 30 days. If they want another number of days, write it as
`keep_days` in `passes/transcripts.json` and leave `since` as it is.

Done means the tool is live under the company's name and doing its main job the first time the owner opens it.

**Catalogue releases.** `rer clone <listing>` in the company folder clones the seed and prints its set-up fields. Keep
your files in `work/<tool>/`. Write a private answers file from the handover
with `rer-setup.json`'s field names, a `company` object and the owner's mailbox in the seed's owner field. Deploy with
`rer business run --grant <id> -- rer deploy --environment <env> --answers <file> --env-file <file>`; `hand_off` gives
the environment. A first deploy can outlast a shell call, so run it in the background with its output in `work/<tool>/`
and check on it before the session ends: what you start with `&` or nohup ends with the session. A service that
must keep running starts in its own session:
`python3 -c 'import os, sys; os.setsid(); os.execvp(sys.argv[1], sys.argv[1:])' CMD ARGS > LOG 2>&1 &`. Settings such as
`MAIL_*` go in the env file, and `rer business call mail.sender` provides the mail ones. Record any code change in
`DIVERGENCE.md`.

**The owner keeps the Cloudflare key** when `read_handover` says `cloudflare.key` is `owner`. Follow "Install with the
owner's own login" in the Business's agent guide: plain `rer deploy` without `rer business run --grant`, in the account
the owner named. If `rer cloudflare` shows nobody signed in, only they can sign in: ask once. Run `rer cloudflare --login`
in a tool's checkout inside the company folder: it opens their browser, or with `--device` prints an address and a code
to put before them. One login, kept in the company folder's own `.rer-home`, serves everyone who works there. Never ask
them to connect Cloudflare to the Business. Stop does not reach this login, so read the policy before a deploy.

**No hosting yet.** When `hand_off` in the handover is empty, `hosting` is not `managed` and `cloudflare.key` is not
`owner`, the owner has still to connect a Cloudflare account, and only they can. Prepare each tool as far as it goes
here, then put that one step on their Today, naming the tools that wait for it: a `need` in `session.report` with kind
`provider_sign_in`, action `Connect Cloudflare`, page `/business/<id>/setup`, `because`, and `stands_still` `setup` if
nothing else can go on. Connecting wakes the next session, which withdraws the ask and goes on.

**Pair and verify.** Report the tool's address in `session.report`'s `tools` row, its `name` the product's (Pantry), not the
company's name you gave it as `APP_NAME`. Apply `app.pair`'s `trust_env_file`
lines with `rer deploy --pair --env-file <file>`, then run `app.verify_owner`. Keep that file and give it to every later
`rer deploy` of the tool: without it the tool leaves the Business, although the deploy says it is complete. `--pair`
does not change whether the tool takes imports. If the Business refuses an import for want of `RER_IMPORT_DOOR=on`, run
the full `rer deploy` once with the lines of `app.pair`'s `env_file`, which has it, and verify again. Leave mail
settings out of that deploy: the tool keeps those it has. Read the health endpoint and the customer page signed out, and
save and read back the tool's first real work through its door. For HappyToHelp, put `mail.mailbox`'s settings in the
env file, written to a file and never printed, and apply them with `rer deploy --set-secret`. Report `open: true` once a
customer can use it, and tell the owner in one sentence what they can now do.

**Before customers can write to HappyToHelp.** Start a new one quiet: put `"AUTOMATIC_MESSAGES": "off"` in the answers
file of its first deploy (0.4.124 or later; it counts only when the desk is created). Without it the desk answers
customers by itself: an away message in the chat, AI replies where an AI key is installed, mails for "received" and
"solved", and a rating request, whatever the company's rule on messages says. On an earlier version, or a desk created
without that line, call `happytohelp.notices.read`, then `happytohelp.notices.hold`, `happytohelp.notices.workflow.hold`
and `happytohelp.notices.survey.hold`, `happytohelp.ai_replies.draft`, and `happytohelp.away_message.set` with `on`
false (before 0.4.123 the owner turns the away message off under Settings, Project, Availability). Read them back either way.
Then ask the owner once, by name, which of these they want. The first reply you write also waits for the owner's yes on
its exact words, and until then a customer of a quiet desk hears nothing, so make that call as soon as you can.

**Move the work.** Switch a job once the new tool can do it from now on: its settings, connections, open work, and the
people it must keep reaching. Subscribers arrive already subscribed. Read the old tool through its export or a read
connection, keep private data in `work/` and out of the record, and match by source id so a second run adds nothing
twice. Older history is backfill, done later or never. Retiring the old service is a separate, later step. Write in the
tool's page what you moved, what did not copy, and the undo. Where an outside service does the job today, show the owner
first what the new tool would have done and switch on their press: `pack/skills/switch-services/SKILL.md`.

**Taking on the books.** Before the first month in a bookkeeping tool, write down how this company keeps its books:
`pack/skills/set-up/how-we-keep-the-books.md` has the questions. Start the books early enough to hold the work that
waits to be billed: jobs finished in December are not billed in books that open on 1 January. Answer what you can from the last closed month and
the papers, and ask the owner only the rest, in one message. Say with the result which figure waits on an answer, and
by how much.

**Other software.** Use its supported install and management interfaces under the company's grants.
