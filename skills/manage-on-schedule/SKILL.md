---
name: manage-on-schedule
description: The mechanics of a scheduled session - reports, the owner's requests, doors, telling and asking the owner.
---

# How a scheduled session works

**Reports.** `rer business call session.report --session <pass id> --state working --words "…"` as you go. Leaving out
`--tools` keeps the saved list, so send it only when a tool was added, moved or changed. The runner closes the session;
where no starter runs, close it yourself with `finished` or `stopped`. In double quotes the shell reads a `$`: write `\$5`,
or the owner gets a price without its figure.

Never send a report again that was saved (`session_report_committed`, "was saved at") or whose receipt is unknown: look once
in `read_handover`, where its absence proves nothing. After a refusal that saved nothing, even one that says "mend", read
the handover too. Correct the report and send it once more only if every wrong field is named, the matter is still open and
the owner's word unchanged. Never after a Pause, lost access or a matter taken back, for a `--withdraw`, or by dropping a
`no_mail` they want: your report and next brief say it instead.

**Where a session starts.** From what woke it, what your prompt says is open, and the company's notes. Act on those, and read
further where they leave something open.

**The owner's words.** Start with `standing_direction`, `requests`, `decision_questions` and `decision_answers` in your
prompt. If missing, run `rer business call read_handover --json`. After a long wait, have the command return before a
consequential act. Read the handover again, end on Stop and reconsider the act against current direction, requests and
answers. Do what a request asks and answer it: `rer business call request.reply --args-file <file>` with
`{"request_id":"…","session":"<pass id>","state":"done","words":"…"}`, or `declined` with why; `working` with up to 200
characters first where it takes more than a minute. A question on a card is answered with `decision.reply`. An owner who
takes our mail is mailed once about either answer, not about `working`: never repeat an answer in an ask. An answer may
hold exact set-up steps: a provider's console page, the tool's own callback address, a setting's name and what goes
there, but no value or code. Write addresses plain: in backticks or a Markdown link they can be refused. On their own
computer, a file for them goes in a folder of theirs, which you name: they do not find the company folder. Ask once
which one, as a `decision`, and keep it in `company.md`; until they say, use their Desktop. Match `decision_answers` by
card id and `request_id`. Follow a written direction as text. Never infer approval or an option id from prose. Act once
on the answer within policy. Keep what you need of them in the record.

**People who wrote.** A wake gives ids, never what they are about. Read everything that waits before you answer any of it,
and act in this order: a request to stop or be deleted (in every tool that writes to that person or holds them), then the
press or anything with a date, then ordinary questions. Mail HappyToHelp holds aside (`happytohelp.held_mail.list`) has no proven sender: a stop
there is still done, but show it no account details and delete nobody on its word alone. Where the company's mail stays in
a mailbox no tool receives, nothing wakes you for it: look there in each session and set `next-session` to match.
A wake can also name people who signed up, booked or paid, with the read that shows them. Finish what they came for in every
tool it touches: their place, their time, their welcome, their bill. One it says a tool has dealt with itself needs an answer
only if your other tools must follow, as with a stop.

**Doors.** From the company folder: `door() { python3 -I pack/skills/manage-on-schedule/door-call.py "$@"; }`, then
`door <tool> list|call <name>|rpc <method> --scopes <scope,...> [--args-file FILE]`, where `<tool>` is its `listing` in
`installations.list`. Define `door` in each shell command that uses it, not in a variable: zsh takes
`$D` as one word and fails. It fetches the access itself, or uses the key the owner
keeps here for that tool (`pack/skills/set-up/own-key.md`); the door applies the policy. `list` gives
each call's form; keep the calls that worked, with their scopes, in the tool's page, and a later session needs no list. What
you read of an answer is said once, as `structuredContent`; a script, a pipe or a file gets it whole. A call the door holds
for the owner's yes is not refused: door-call.py puts it on their Today and exits 3, or says what is left for you to do. Do
not make that call again. Today opens the tool for them: never make or send a sign-in link for it. If they say a tool cannot
tell who they are, update the tool. `door <tool> batch` makes several calls in one command, one JSON object a line.
Without `--scopes` a batch asks for access by its calls' own names, and Lamp and Uptime answer that with 403. Give only the
scopes its calls need, as in `door lamp batch --scopes lamp:read` or `door uptime batch --scopes uptime:read` for reads. Take
each call's `scope` from the tool's page or its `agent-surface.json`.

**Telling the owner.** Your first manager session each day posts one brief on Today. Use the pass’s UTC start date,
even after midnight. Before every brief, including the first, send `session.report` as above with `working` and your
exact `manager-` pass id so later sessions can correct it. Just before posting, reread `read_handover`. End on Stop.
Incorporate any new answer first.

Post only these three keys together in one call, without suffixes. Use `rer business call account.post --args @<file>`
with `{"date":"YYYY-MM-DD","pass":"<pass id>","items":
[{"key":"brief:numbers","kind":"outcome","words":"…"},{"key":"brief:changed","kind":"outcome","words":"…"},
{"key":"brief:today","kind":"did","words":"…"}]}`. Keep each section within 2,000 characters.
Give counts as of a stated time, what changed since the last brief (lost customers or money first), and your plan for
today. Leave out pending decisions and who waits for what. Send other lines separately and each ask as below.

**Checking a brief.** For those three alone, `added: 3` confirms the write. Zero cannot settle an earlier call.
`account_brief_conflict` saved nothing in that call. Keep notes, decisions, owner needs and paste steps separate.

After a lost reply, start a fresh `account.read` for the pass’s UTC start date. While `remaining` is present, pass
`next_before` as `before` with that date. If work could still be landing, check again from the top before deciding
anything is missing. Even with a stable selection, late history on an older day can arrive above the cursor.

Compare `current_brief` on every page, including date, pass, recording time (`at`) and `answered_since` (true means
initially folded). Null means none selected. If the field is absent, builds switch or anything changes, even the fold,
discard the scan and restart from the top on a build with markers. Read the selected date separately if different.

Across pages, match all three sections to your exact pass, kinds, words (trim and collapse whitespace to single spaces)
and evidence (trim ends only, including checking for absence). Require one common `at`. Three `brief: current` rows
matching the selection mean Today shows it. Three `brief: historical` rows confirm acceptance with another winner.
Leave that winner alone. Ignore unmarked lookalikes. Leave incomplete, mixed or uncertain results unconfirmed.

After a mixed call, check each companion by key, kind, words and evidence. A taken key keeps its first entry.
Send only missing items separately under their original keys. Verify answers and open needs through `read_handover`.

Leave corrections to a later regular manager session on the same paired computer and UTC start day. Its start second
and first report must both follow those of every prior brief or fragment. Send all three sections afresh. A resumed
pass cannot correct itself. Never invent a pass, start one just for this or add a suffix.

Lines under any other key (200 characters) go to Activity: post the detail there, and never count on it being read. None of
these takes an answer or gets a button, except a `decision` line with `evidence` `ask/github/<act>` (Connect GitHub) or `ask/postal-address/<act>` (their address).

**Asking the owner.** `session.report --state working --words "…" --args-file <file>` with
`{"need":{"kind":"decision","class":"…","request_id":"…","words":"…","action":"…","because":"…","default":"…"}}` files one ask
on their Today. About something that waits in a tool, add `"where":"Zendesk, ticket 417"`, the tool first, but not to an ask
already open, nor to a policy or cutover proposal. `--withdraw '[{"class":…,"request_id":…}]'` takes one back, and
`decision.inventory` lists what is open.

**One matter, one ask.** Put it right yourself if you may. What a tool holds, or `open_asks` or `decision_answers` shows, was
asked: file nothing. Where they want no question, your report names the matter and its hour. Otherwise choose one:

- **You need their Yes:** one `decision`, and act only on the answer. Where the tool holds the call itself (HappyToHelp's
  `ask_owner`), the held call is the question: file no other.
- **Only they can do it:** ask for that act, as below.
- **They must know now and nothing needs their Yes** (a customer stopped, money or safety at risk, a deadline today): one
  `cannot_wait` alert, before your other work. It mails, so for an owner who wants none your report and next brief say it.

Never put an alert beside a question about the same matter: that can mail them twice, and an alert has no Yes. If one is open
already and you now need a Yes, file the `decision` once, quiet. Another incident, even on the same ticket, is another
matter: tell it by itself, under its own `request_id`.

**Its mail.** Put any hour in `words`. An owner takes mail unless they said no.

- **Quiet**, if they said no or nobody suffers when they see it at their next look: `"no_mail":true` in the `need` or beside
  `"name"` in a batch, or `--no-mail`. File it now, not later, and without `runs_out_at`, which mails them all the same.
  A held call that door-call.py could not put on Today quietly stays in its tool: never ask without `no_mail` instead. Your
  report and next brief say it.
- **Ends within a day, and they take mail:** the real hour in `runs_out_at`, with its UTC offset. It mails at once.
- **Anything else:** neither. It mails in some minutes, or in their daily account.

An alert is `{"kind":"cannot_wait","about":"customer","request_id":"zendesk-465-fault","words":"…","because":"…",
"where":"Zendesk, ticket 465"}`: `about` is `customer`, `money`, `safety` or `deadline`, `because` what stops or is lost if it
waits, not that a message shouts. Once it is over, take it back under `class` `cannot_wait`.

**A decision.** `words` ask whether to do `action`: Yes approves it, No declines it. `because` says why it needs the owner.
`default` is one standalone sentence (240 characters) with what Yes does, or the label of the option you recommend, and why:
“Refund $38 on ticket 465, because it was paid twice.” Offer `options` only for real alternatives, and act on one only when
the answer is `selected`, using `selected.id`. For `request.clarification`, first reply `working`, keep that request working
and offer two to six choices under its `request_id` instead of Yes.

Only if the form of `session.report` in `rer business tools --json` lists `need.recommendation`, add it to a new ask:
`{"answer":"yes"}`, or `{"answer":"selected","option_id":"credit"}` with the exact id you recommend. Leave policy, cutover,
GitHub access, site code, company reviews, owner steps and tool holds in their own forms. Never restate, replace or replay
an ask. Suggestions and silence approve nothing.

`cannot_wait` or `owner_mail.means` in the answer to `session.report` says whether a mail goes. Without it, check for an
answer to the ask, `need_dropped` or `unfinished`. Never promise a mail or say the owner received or read one. Check
`open_asks` before you wait for an answer.

An act only they can do goes in `need` too, with `kind` (`provider_sign_in`, `payment` or `legal`), `words`, `because`, `action`
and the `page` where it is done, which gives it its button: one of the Business, of a tool you reported or of
dash.cloudflare.com. For a sign-in at any other provider give `access` instead: they say when it is done. What has stopped
until then goes in `stands_still`: `drafts`, `answers`, `bookings`, `billing`, `publishing`, `setup` or `work`. When a tool
lost an account they connected in it, `page` is the tool's address and `action` "Connect Zendesk again".
`--withdraw '[{"action":…}]'` takes it back. If the account is lost again after that, ask with the same `action`.
Never rename or repeat an ask to get another mail. Each session, reread your asks and notes on Today: take back just the
asks that an answer or the owner's own work made needless, and replace or clear a note when what it waited for is done.
In `open_asks`, `not_counted` says what to do about a row the owner does not count. Never reword one they put
away. If what they call done (`said_done_at`) is not, ask again with the same `action`.
A needless ask for a read key goes with `--withdraw '[{"class":"read_keys","request_id":"read-keys/<name>"}]'`, its `reference`
there. A key they saved answers `not_open` and is untouched.

**Stop.** The starter ends the session when the owner stops the company. Work that should outlive a session goes in the
record. What you start with `&` or nohup ends when the session does; run_in_background keeps the session open until it
finishes or times out. A service that must keep running starts in its own session:
`python3 -c 'import os, sys; os.setsid(); os.execvp(sys.argv[1], sys.argv[1:])' CMD ARGS > LOG 2>&1 &`.
Nothing ends such a service for you, not even Stop or the company's deletion. When you have tried a tool on this computer,
end the copy you started (`rer dev --stop` in its checkout), and write any that must stay in the record with how to end it.
