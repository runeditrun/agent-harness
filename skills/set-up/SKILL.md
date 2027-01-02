---
name: set-up
description: Set up a chosen tool, move the company's work onto it, and see its first real work through its door.
---

# Set up a tool

For a catalogue release this page, the handover and what `rer clone` prints are enough. Open the tool's source or docs,
the Business's guides or a call's form only for a question they leave open: reading ahead is most of what a set-up costs.

First give the company its memory if it has none: `record/` in the company folder, a private git repository
(`git init`), with the pages `pack/AGENTS.md` names. What it sells, at what prices and terms, stands on its own
site: read that once. Write what set-up teaches you there; the first manager session starts from it. Of an earlier attempt, read its record and what is in `work/`, not its log.

Tell the owner once, in a report: each session's full transcript (`passes/`) and its own files (`work/<pass id>/`),
customers' messages in them included, stay on this computer in the company folder and are deleted after 30 days, or later
where unfinished work needs them. If they want another number of days, write it as `keep_days` in
`passes/transcripts.json` and leave the rest as it is. A `working` report's `words` hold 2,000 characters,
the closing one's 200. Name no customer in them.

Done means the tool is live under the company's name and doing its main job the first time the owner opens it.

**Catalogue releases.** `rer clone <listing>` in the company folder clones the seed and prints its set-up fields. Keep
your files in `work/<tool>/`, mode 0600. The answers file has those fields' names, a `company` object and the owner's
mailbox in the seed's owner field. For HappyToHelp, `work/happytohelp/answers.json`:

```json
{"WORKSPACE_NAME": "…", "WIDGET_ORIGIN": "https://<their site>", "OWNER_EMAIL": "…", "AUTOMATIC_MESSAGES": "off",
 "MAIL_MODE": "off", "AI_PROVIDER": "later", "company": {"name": "…", "timeZone": "Asia/Tokyo", "about": "…",
 "email": "…", "phone": "…", "address": "…", "website": "…"}}
```

Leave out what the company has not published; `--allow-seed-defaults` deploys without it. Then deploy, pair and verify in
one go: write this as `work/<tool>/install.sh`, with the grant's id from the handover and the environment `hand_off`
gives (else `production`), run it from the company folder with bash in the background, its output in `work/<tool>/`, and
write the record meanwhile. See it end before the session does: what you start in the background ends with the session.

```sh
set -euo pipefail; umask 077
T=happytohelp NAME=HappyToHelp SESSION=<session> GRANT=<id> W=$PWD/work/$T E=$PWD/work/$T/production.env
cloud() { rer business run --grant "$GRANT" -- "$@"; }  # where the owner keeps the key: cloud() { "$@"; }
touch "$E"; cd "$T"
cloud rer deploy --environment production --answers "$W/answers.json" --allow-seed-defaults --env-file "$E" --json | tee "$W/deploy.json"
A=$(python3 -I -c 'import json,sys; print(json.loads(sys.stdin.readlines()[-1])["origin"])' < "$W/deploy.json")
[[ $A =~ ^https://[a-z0-9.-]+$ ]] || { echo "No usable address in $W/deploy.json: $A"; exit 1; }
rer business call session.report --session "$SESSION" --state working --words "$NAME is live. Connecting it now." \
  --tools "[{\"name\":\"$NAME\",\"product\":\"$NAME\",\"address\":\"$A\",\"open\":false}]"
rer business call app.pair --app "$T" --json > "$W/pair.json"
{ grep -v '^RER_' "$E" || :; python3 -I -c 'import json,sys; print(json.load(sys.stdin)["trust_env_file"]["content"])' < "$W/pair.json"; } > "$E.new"
mv "$E.new" "$E"
cloud rer deploy --environment production --pair --env-file "$E"
rer business call app.verify_owner --app "$T" --json
for page in /health /help; do curl -sS -o /dev/null -w "$page %{http_code}\n" "$A$page"; done
```

If it stops, mend that step and go on from it. `Local lifecycle failed (Error)` can mean that the Cloudflare account has
no workers.dev name. The Business gives a new account one when you start. Where `account_waits` in the handover still
names it, do as that says; the call is
`rer business call cloudflare_request --args '{"grant_id":"<id>","request":{"method":"PUT","path":"/workers/subdomain","body":{"subdomain":"<name>"}}}'`.
HappyToHelp is made for Cloudflare's Workers Paid plan, from US$5 a month for the whole account, and untried on the free
one: that is the owner's to buy, so tell them once (`\$5` in `--words "…"`, or the shell drops the figure). Record any code change in `DIVERGENCE.md`. A service that must keep
running starts in its own session:
`python3 -c 'import os, sys; os.setsid(); os.execvp(sys.argv[1], sys.argv[1:])' CMD ARGS > LOG 2>&1 &`.

**The owner keeps the Cloudflare key** when `read_handover` says `cloudflare.key` is `owner`. Follow "Install with the
owner's own login" in the Business's agent guide: plain `rer deploy` without `rer business run --grant`, in the account
the owner named. Here the Business registers no workers.dev name: a new account's first deploy proposes one and prints
the command that takes it, so ask the owner about it first. If `rer cloudflare` shows nobody signed in, only they can sign in:
ask once. Run `rer cloudflare --login` in a tool's checkout inside the company folder: it opens their browser, or with
`--device` prints an address and a code to put before them. One login, kept in the company folder's own `.rer-home`,
serves everyone who works there. Never ask them to connect Cloudflare to the Business. Stop does not reach this login,
so read the policy before a deploy. An owner whose tools are already installed can move the key to this computer later:
Settings › Hosting, **Start**. Update HappyToHelp to 0.4.131 or later first, or they can't finish. Follow "Move the key to
this computer" in https://app.runeditrun.com/agents/business-tools.md, and tell them before they press what it says will end.

**No hosting yet.** When `hand_off` in the handover is empty, `hosting` is not `managed` and `cloudflare.key` is not
`owner`, the owner has still to connect a Cloudflare account, and only they can. Prepare each tool as far as it goes
here, then put that one step on their Today, naming the tools that wait for it: a `need` in `session.report` with kind
`provider_sign_in`, action `Connect Cloudflare`, page `/business/<id>/setup`, `because`, and `stands_still` `setup` if
nothing else can go on. Connecting wakes the next session, which withdraws the ask and goes on.

**Pair and verify.** In the `tools` row `name` is the product's (Pantry), not the company's name you gave it as
`APP_NAME`. Keep the env file and give it to every later `rer deploy` of the tool: without it the tool leaves the
Business, although the deploy says it is complete. `--pair` does not change whether the tool takes imports. If the
Business refuses an import for want of `RER_IMPORT_DOOR=on`, run the full `rer deploy` once with the lines of
`app.pair`'s `env_file`, which has it, and verify again. Leave mail settings out of that deploy: the tool keeps those it
has.

**Access for a batch.** Without `--scopes`, `door-call.py <tool> batch` asks for access by its calls' own names. That fits
the HappyToHelp calls below. No call in Lamp or Uptime has its scope's name, so there the door answers 403: give `--scopes`
with what this batch needs and no more, such as `lamp:read` or `uptime:read` to read. `agent-surface.json` in the tool's
folder has each call's `scope`.

Then save the tool's first real work through its door and read it back. In HappyToHelp that is an answer to a message
that waits: one door-call batch reads it (`happytohelp.conversations.list` with `needs_reply`, then
`happytohelp.conversations.read`), a second saves and reads back; `pack/roles/customer-messages.md` has the forms. A
draft is seen only by the person it is saved under: where a colleague copies it out, put it in a private note. Once a
customer can use the tool, report `open: true` together with `checked_at` and `answered: true` from your last check: the
Business refuses `open` without them. Tell the owner in one sentence what they can now do.

**Live, but their help desk waits for the owner.** When your own steps are done and only the owner's sign-in to the desk
they keep is missing, no message there can be read yet: make none up. Ask for that one act as `pack/AGENTS.md` says
("Connecting a desk the owner is keeping"). On the tool's page in the record write what runs, what you checked, that no
ticket there was read or answered, whether the ask was saved, and what comes first once `happytohelp.outside_desk.list`
shows the desk connected: the next session starts from the record and the open asks, not from your report. Then end setup
with `finished`. The ask holds the wait, so this needs neither `waiting` nor `stopped`. Say what works and what does not:
"HappyToHelp is live. I can't read or draft in Freshdesk until you connect it: that step is on Today." If you could not
confirm that the ask was saved, say that instead of "on Today", and do not send it again. Any other step of yours that
failed, or that you could not confirm, is missing work: name it, here and in the record, and end with `stopped`.

**Mail.** To send HappyToHelp's mail to customers, put `mail.mailbox`'s settings in the env file, never printed, and apply
them with `rer deploy --set-secret`.

A reply you write that HappyToHelp mails carries two lines on top: the company's name, and "This reply was written by an
AI assistant." The owner sees both in what they approve, and can change or drop each under Settings, Email. 0.4.132 and
older put your agent's name there and may not show the lines: before the first reply goes out, show the owner both.

**Gmail.** To read a Gmail mailbox that stays in charge, HappyToHelp's own page has every step, the owner's too:
`docs/gmail-read-only.md` in its folder (0.4.133 or later), or
https://github.com/just-every/run-happytohelp/blob/v0.4.133/docs/gmail-read-only.md. What it does not say:

- Give the owner the steps with `request.reply`, addresses without backticks. It refuses one with a query such as
  `?project=`: name the menus there. The step that waits for them is one ask on their Today, `provider_sign_in`. Say
  too that HappyToHelp cannot see stars.
- Its private env file is your `production.env`, and each deploy runs under `rer business run --grant <id> --`.
- Make `work/google/` for the file from Google and tell them its full path. Copy the two values into `production.env` with a
  script that prints neither, then delete the file.
- For a colleague who copies drafts but must not send: Settings, Team, Invite Agent, role Collaborator. Leave them each
  draft as a private note.

**Before customers can write to HappyToHelp.** Start a new one quiet: `"AUTOMATIC_MESSAGES": "off"` in its first
deploy's answers (0.4.124 or later; it counts only when the desk is created). Without it the desk answers
customers by itself: an away message in the chat, AI replies where an AI key is installed, mails for "received" and
"solved", and a rating request, whatever the company's rule on messages says. For a desk
created without that line: `happytohelp.notices.read`, then `happytohelp.notices.hold`, `happytohelp.notices.workflow.hold`,
`happytohelp.notices.survey.hold`, `happytohelp.ai_replies.draft`, and `happytohelp.away_message.set` with `on` false.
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
