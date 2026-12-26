---
name: compare-replies
description: Before an owner switches on sending, show what you would have answered beside what their people really answered. replay.py goes through up to 90 days of support messages in HappyToHelp, imported history included, without seeing the real answers first; the owner opens one page, worst cases first. compare.py is for what HappyToHelp does not hold (outbound, messages it never received), one dated page from your own evidence file; its `drafts` gives the words of your drafts alone, without customers' details. Neither sends anything.
---

# If sending had been on

An owner deciding whether to switch on sending wants to see first what it would have done with recent messages. This
is the case by case part, for messages; where a helpdesk or mailing service is being replaced, its totals and telling
cases go in that service's document on Switching (`pack/skills/switch-services/SKILL.md`).

**Support messages: one command, one page.** The company's messages have to be in HappyToHelp (0.4.121 or later, its tool
list has `happytohelp.switch_on.compare`); imported history from the old desk is enough, and the old desk is not touched. From
the company folder:

    python3 -I pack/skills/compare-replies/replay.py write
    python3 -I pack/skills/compare-replies/replay.py compare

1. The first `write` takes up to 40 messages spread evenly over the last 90 days (change the window with `--days`). For each it starts a
   `claude` session with no tools, no files and no memory, which gets that conversation as it stood when the customer
   wrote and what the company knew by then: its earlier answers to similar messages and its help articles of that time. So
   the answer cannot be copied from the real one or from anything later. It records the answer in HappyToHelp.
2. `compare` then sets each beside the real answer in another such session and records `well`, `different` or `wrong`, with one
   sentence for the owner. What you would have left to the owner is not judged. HappyToHelp marks by itself every answer that
   says something about money that the real one does not, whatever the verdict is.
3. Tell the owner what each step used and show them Reports, Before you switch on. `compare` reads all turns waiting
   for comparison, regardless of the write sample. Report any gaps alongside the counts. Token and API price figures
   cover only sessions that reported them. Missing figures, including those for `--writer`, leave the total unknown.
   Replay withholds advice to expand and estimates for the whole set when this or an earlier run has unresolved
   issues or incomplete usage. A cost estimate also needs reliable listing totals.

**What counts.** Each run counts a save only when HappyToHelp returns `recorded.id` and `recorded.message_id`
matching the original conversation and incoming message. `write` reports exclusions separately from answers.
An answer with `would: hold` can have a confirmed save. A save held for approval stays unconfirmed.
These receipts identify the turn. They cannot prove the exact answer pair, delivery or readiness to send.

**Returning after a stop.** Use the same company folder and run just one replay there at a time. Keep
`work/replay/state.json` private and intact. It holds the sample, usage, counts and a `turns` list for each new
run. Each entry has the conversation and incoming message IDs, the kind of save (answer, exclusion or
comparison) and the outcome. It contains no message, reply, verdict, approval details or request key.

Replay records the plan before work, then marks each save `in_flight` before sending it and records the result
as it arrives. A comparison session can cover eight turns. If interrupted on the second save, the first can
be `confirmed`, the second `in_flight` and the rest `not_attempted`. An interrupted run's session counts and
reported usage cover only what reached disk. Its totals remain unknown.

- `not_attempted` and `no_access` mean no save was sent. Eligible turns can resume normally.
- `in_flight` means the call may have gone through. Treat it like `uncertain` (including a lost or mismatched
  receipt). Check the original turn in HappyToHelp. For `held`, wait for the decision and check what actually
  ran. Respect `refused`. Neither a decision nor a turn leaving the listing proves a save.
- Those four unresolved outcomes block the message across changes of sample, customer list or step.
- A `confirmed` save in any run, even an interrupted one, blocks another save of the same kind for that
  message. A confirmed answer can still go on to comparison. A corrected customer list can move a turn
  from `looked` to exclusion or from `left_out` to an answer. A stale `not_looked` listing cannot reverse
  a saved proposal. Returning to a kind already confirmed is a revision.

When a blocked message is selected or due for exclusion, replay reports the earlier references, records
`blocked`, continues independent work and exits 1. It skips the context read, session and save for that turn.
It counts no new attempt or receipt. Earlier gaps remain visible even on an empty listing or a later success.

**After checking.** A reference such as `2:3` means the third entry in the second run's `turns`, counting
from one. Inspect it locally with `python3 -I -m json.tool work/replay/state.json`. Check HappyToHelp. If the
outcome is unknown, leave it blocked. Only if you established that a fresh save is needed and permitted,
run the intended command with the same filters and rules and the appropriate references.

- For an unresolved attempt that did not run, give `--reviewed 2:3`. If it ran, do not retry it.
- For an intentional replacement of a confirmed save, give `--revise 2:3` only after deciding to replace
  that specific record. A changed listing alone is no reason to do so.

Give one flag per earlier attempt requiring review or revision. Each applies only to that message,
conversation and kind of save in this invocation. Reviewing a held answer cannot allow an exclusion or
comparison. A changed conversation ID also blocks the save. Neither flag selects a turn, grants approval,
supplies a receipt or clears earlier gaps. A fresh call gets a new key and can itself be held or refused.

Older files have only totals and possibly a sample. Those cannot identify which saves ran, including
exclusions. For an incomplete legacy run replay stops before calls. Only after independently accounting for
the **whole** run and checking the intended work is safe, give its run number alone, such as `--reviewed 2`.
If you cannot establish that, stop. Never delete history, restore a stale copy or change folders to resume.
Older replay versions ignore the guard. If rolling back the code, keep the latest state and suspend replay
until a version that understands it is back. Rolling back code cannot undo a save in HappyToHelp.

**Returning to a sample.** Plain `write` keeps the same IDs, even an empty selection. It reports how many turns
are eligible in today's listing, how many it selected and how many fall outside the sample. Exit 0 applies to
the selected work. Zero selected can still leave eligible messages on the owner's Left out page. Editing a
customer file changes eligibility without refilling the sample. Exclusions apply across the list even on a
sample run.

Once earlier outcomes are settled, keep the same customer file, days and rules. To replace the selection,
use `write --customers work/customers.csv --sample 10` for up to ten currently eligible turns, or omit
`--customers` if you used no list. This is a new sample and can still miss a corrected address. Only where
the owner wants every eligible turn and the plan covers it, use `--all` in place of `--sample 10`. It keeps
the saved sample intact. Already answered turns still on the customer list stay answered.

If a model session had tools, replay discards that session's answer or judgments and stops starting work.
Other sessions already in progress can still save. Read the confirmed counts, unconfirmed selections and
exclusions, and the reported issues together. A successful later run cannot clear an earlier gap.

Read the page yourself before you hand it over: `happytohelp.switch_on.read` with `{"view":"wrong","days":90}`, then `money` and `hold`.
Each answer stands beside your people's first reply, even where they corrected it later, so a real answer can be the one that
is wrong; say so where you see it. `before` is what the customer had already been told: read it before you call a statement false. Tell the owner what went wrong most and what you need, not only the totals.

- **Only people who are still customers.** HappyToHelp does not know who still pays, so without a list everybody who wrote is in.
  Take the addresses of today's active customers from the billing service, if the company gave you access, or ask the owner for
  that export (any CSV or text file with the addresses, only of those who are customers today: everybody in the file counts as one). Then
  `write --customers work/customers.csv`. Messages from anybody else, also people who only asked before buying, are
  left out, counted on the page and listed there under Left out. Tell the owner how many, from which list and day, and
  that a customer who writes from another address than the one that pays is among them. Add the address, or
  `@company.example` for a whole company, to make those turns eligible. See Returning to a sample above.
  A list that comes after the first run works too.
- **Do not write or correct these answers yourself.** You can read the tickets, so you may know how they ended. An answer that
  is recorded again is marked on the page.
- **Rules the owner gives you now** (refund days, what may be promised) go in a file: `--rules FILE`. Never put there what you
  learned from the old answers: that would show the sessions what came later. `write` reads the file as UTF-8
  before any calls. If it cannot read the rules it exits 2 and leaves the sample and exclusions alone.
- **Which model.** `--model` takes the one that will answer customers later; without it, `claude`'s usual one. `--parallel` is 4.
- **Another agent than Claude Code**: `--writer 'COMMAND'` gets the task on standard input and prints the JSON. It must have no tools:
  a session that can open files or call the door is not blind, and the command cannot check that for you.
- **It would have been answered elsewhere** (by the owner's scripts, say): `happytohelp.switch_on.outside` with `state` `answered`
  (with `text`, and `at` in Unix milliseconds) or `not_answered`, only for what you know. Then run `compare`.

**Message by message**, for the few that come in from now on: `happytohelp.switch_on.read` with `{"view":"not_looked"}` lists the
messages you have not recorded (ids and times, the last 14 days unless you give `days`), with one `message_id` alone it returns
that conversation as it stood, and `happytohelp.switch_on.propose` records `would` (`reply`, `act`, `hold` or `none`), the exact
`reply`, the `action` or why, and in `needs` what you need from the owner, in the same words for the same need. On a version
without `happytohelp.switch_on.compare` this is all there is, and the list still carries later messages: read each
`message_id` alone before you write.

Recording sends nothing: no customer sees it, and it makes no draft, message, job or notification and changes no
ticket. `read` uses the scope `happytohelp.conversations.read`, and `happytohelp.articles.read` for the articles; `propose`,
`outside` and `compare` use `happytohelp.conversations.draft`, act as the person the grant names, who must be allowed to
reply in HappyToHelp, and each needs a new `idempotency_key`, also to correct a record. Call them as any tool:
`python3 -I pack/skills/manage-on-schedule/door-call.py happytohelp call happytohelp.switch_on.propose --scopes
happytohelp.conversations.draft --args-file <file in work/>`. The door applies the signed policy as to any call.

**What HappyToHelp does not hold.** `compare.py`, below, is for that: messages it never received (from a source whose import
stopped, say) and outbound to prospects and subscribers.

`compare.py` turns an evidence file you write into one dated comparison of what that page does not cover. It is
optional and read-only: it reads that file and nothing else, opens no network connection, starts no other program,
and sends nothing. That is a fact about this command; what was sent at the time is only what each turn's facts say.
What goes in the file is yours to choose and judge.

**What the owner opens it to learn**, all in the first screen: what would have gone out; what would have been passed to
them or held; what is not known; where a send would have collided with one their own scripts already made; and what you
need from them to know. Then each case beside what happened. The command works the totals and the ask out from your
turns, so write the turns and let it count.

**Outbound counts as much as support.** Take recent turns of both: messages that came in, and messages you would have
started. With no prospect or subscriber turn in the file, the page says that part is not known, never none.

- `outbound` (`prospect`, `subscriber` or `customer`) marks a message you would have started. It has no message in, so
  leave out `received_at` and `customer_words`; `mine.would_send_at` is when it would have gone. One message to a list
  is one turn, with the size of the list in `mine.people`, or `unknown` where you cannot tell; left out, it is one
  person. Name the `thread` as you like (the person, the list). Its `actual` is what that person was sent at the
  time, by a script or by hand.
- `mine.action` `pass` puts the turn in front of the owner to answer or decide, with what you would tell them in
  `words`; `hold` keeps it unsent for another reason. A `do` counts as no reply or send: where a message goes with the
  action, use `reply` or `send`, with the action in `mine.why`.

**Collisions.** `collides` says whether this person was already sent, by one of the owner's scripts or by hand,
something your message would have repeated or crossed: `yes`, with what and when in `collides_why`; `no`, once you have
read enough to rule it out; otherwise `unknown`, which is also what leaving it out means. How close is too close is your
judgment. `scripts_read` says once, as text or a list of texts, what you read of what those scripts sent (which log,
days, how you matched people). A `no` or `yes` with neither that nor a `collides_why` counts as not known: nothing
loaded is not nothing sent. A script's plan or queue is not a send. Look first where you already have access, then build
the page anyway: it asks the owner for the scripts' send log itself wherever a collision is open. `needs_from_owner` is
for anything else only they can give.

**The evidence.** `python3 -I pack/skills/compare-replies/compare.py template` prints an empty file. Per turn: the
conversation and the message in it as the source names them (`thread`, `turn`), when it came in, where you read it
(`source`) and, if you like, its desk (`desk`), the customer's words, whether you judge it `real`, `test` or `unknown`
and why, whether you had seen the actual answer before you drafted, or decided where you give no draft words
(`seen_answer_first`), what you would have done (`mine`: `reply`, `send`, `do`, `pass`, `hold`, `nothing` or `unknown`,
with the words and to whom), and what actually happened (`actual`; `reply_id` names only a later public staff answer
you take as this turn's reply). Any turn you can already read with the access the company holds will do. A few turns
are enough; nothing needs to be complete. `read_note` says what you read, with which access, how far back it reached
and what you could not read.

**Desks.** A conversation is a thread within one desk, and a message is a turn within that; two desks may both have a
thread 1 with a turn 1, or number one thread's turns differently, and stay apart in the duplicate check, the order,
the headings, the totals and every judgment. A turn's desk is its `desk` text, trimmed at both ends; without one, its
whole trimmed `source`; without either, the unnamed desk. Both are text when given. It is taken exactly as written,
with its case, punctuation and inner spaces, and never split or guessed: `Help (East)` and `Help (West)` are two
desks, and so are `support tool` and `support tool (web form)`. Where your `source` text varies between turns from
one desk, give those turns the same `desk`. The same desk, thread and turn twice is refused. Nothing else joins two
desks: the same person, address or words in both are no evidence that two turns are one, and no author is matched
across desks or imports. A message you found in two desks is entered once, with the other named in `gaps`. The page
shows each turn's `source`, and names the desk in a conversation's heading where two desks have the same thread
label.

**As exported.** The file is UTF-8 JSON, with or without a byte order mark, and its words may be written as characters
or as `\u` escapes, as many exports write them: the same turns pass or fail alike. Its content, as UTF-8, stays under
2,000,000 bytes; a larger file is refused whole, never cut, so split it into two comparisons. A `\u` escape cut in
half is refused by its turn.

**The premise.** `mine` is what you would have done had sending been switched on. A `pass` or `hold` is one you would
make even then, for a reason of your own judgment; that sending is off today is not a reason, or every turn would be a
hold. Where what you can read does not let you judge a turn at all (it points to a photo or an earlier message you
cannot see, say), `unknown` keeps it, with why in `mine.why`: it stays in every total, counted apart, never as a hold,
as nothing or as a match. It has no draft, so `seen_answer_first` on it says only whether you had seen the answer
first, never "before drafting", and a `same` other than `unknown` on it is shown with a Check line and counted in no
judgment. A left-out or other action is refused, never taken as unknown. A draft is the words you give with a `reply`,
`send`, `do`, `pass` or `hold`; a `do`, `pass`, `hold` or `nothing` without them is a decision, not a draft: it keeps
its judgment and is shown and counted as seen before deciding, never before drafting, with no draft or independence
said of it. Words or a recipient on a `nothing` are shown with a Check line and are no draft.

**A missing photo.** Where your full read of the same ticket returns `attachments`, a file is this turn's only where its
`message_id` is this message's `id`, at the revision and role you checked: that shows a file linked, not what it
shows. On a turn your read covers, no such row means no file visible on it; a file row with no message you hold leaves
its turn and author unknown. The same filename, type and size on a later staff reply is no evidence of the customer's
file. Metadata is no look at the photo: where judging needs to see it, the turn stays `unknown`.

**One turn per original message.** A mail copy of the same message (its inbound mail beside the web-form
message, say) is not another turn: name it in `gaps`. One staff answer to two turns is listed under each, with its
facts on each; two staff messages answering one turn are one turn, with the one you take as its answer in `reply_id`
and the other in `note`. Every total on the page, in the terminal and in `counts.json` is per turn, so a
shared answer counts once on each of its turns; no total is of distinct answers, sends or recipients, and the
command does not try to work those out.

**Times.** A time carries its zone (`2026-12-18T09:14:00Z`, `2026-12-18T19:14:00+10:00`); a clock time without one
is refused, because it has no place in time. A date alone (`2026-12-18`) is fine when only the day is known, and null
when nothing is. A date-only or undated turn is shown as such, and where the dates given cannot tell which of two turns
in a conversation came first, the page says the order is not known.

**Four facts about the actual reply, each yes, no or unknown.** `recorded` is about the reply turn: it exists in the
tool's record. The other three are about its mail copy to the customer who wrote this turn: `attempted` (a send of
that copy was tried, which a provider's acceptance shows), `held` (kept back on purpose), `delivered` (a delivery to
that person is reported). One does not imply another: a staff answer can be recorded while its mail never went, a
provider's acceptance is an attempt, not a delivery, and the customer reading the answer later in a portal is
neither. Put in `actual.note` what the four facts cannot hold: a copy that stopped and why, copies to anyone else,
later portal access. The page shows that note by your judgment, with whether you saw the answer first. Missing mail
evidence is not a stop. The page states each fact as given; unknown stays unknown. `same` is your own judgment of the
pair (`same`, `partly`, `different`, `unknown`).

**From the support read you already have.** Where the company's existing access includes HappyToHelp's agent door
(where it has the page above, a message HappyToHelp holds goes there, not in this file):

- A known ticket needs only `happytohelp.conversations.read {id}`. Where `happytohelp.conversations.list` is already
  allowed, `{}` or `{q}` returns up to 100 most recently updated conversations matching the subject, before any target
  filtering and with no date filter. The full read returns the messages saved for that ticket, within the revision
  limit below and only as far as the saved history reaches; `needs_reply` returns less.
- Each message has `id`, `revision`, `created_at`, `actor_role` and `content`. The customer's message is `turn`, the
  later public staff message you take as its answer is `actual.reply_id` (never a private note, an AI or system turn
  or another customer message), with `prepared_by` in `actual.by` where present. Zendesk's public end-user turns
  arrive as contact and agent or admin turns as operator; private notes are separate, and AI or system turns are not
  staff replies. Later public staff turns count in context, not only the next.
- Gaps: 0.4.97 returns the first 1000 revisions and 0.4.106 the latest 1000. A ticket whose `last_message_id` is not the
  last message you read has more than you hold.
- Reading the history shows you the real answer, so `seen_answer_first` is usually yes.
- Where 0.4.107 or later is installed, each public message keeps its own author, who after a merge or transfer need not
  be the ticket's opening requester. Compare contact references inside one ticket only, tell identical words apart by
  message `id` and `revision`, check `prepared_by`, and leave a missing or erased author unknown. Where the requester
  a mail status speaks of is not this turn's author, `attempted` and `delivered` for that author stay unknown.
- 0.4.107 and earlier silently ignore `mail_stopped` and `stopped_message_id` and return the ordinary list or
  transcript: such a result is not filtered and shows no stop.
- Where your read returns `email_status.requester_copy` (0.4.107 has none), it tells apart whether the requester was
  included in the mail (not included: `attempted` no), the provider's acceptance of that copy (`attempted` yes), its
  delivery (`delivered`) and the requester's current access in the portal (a note, not delivery). A lost
  acknowledgement leaves acceptance, and so `attempted`, unknown.
- Without it, as on 0.4.107 and earlier, `email_status: sent` says some copy was accepted, not that the requester's was:
  identical mail counts can hide a requester who opted out. `attempted` and `delivered` for the requester stay unknown
  unless other evidence shows them; say what the status showed in `note`.
- Without a catch-up only the saved history to its known coverage is visible: a later answer may be missing, and real
  or test and delivery stay unknown without other evidence. A ticket's place in a waiting queue, or mail evidence that
  is missing, says nothing about whether a reply was sent, held or stopped.

None of this needs new access or an import; it uses what the company already reads.

**The comparison.** `python3 -I pack/skills/compare-replies/compare.py build work/comparisons/evidence.json` checks the
file, refuses the whole of it with one line per problem when something is unclear (a turn named twice, a reply
without its words, a value outside its list, a time without its zone), and otherwise writes three new files to a new
folder, `work/comparisons/<UTC time>/` (or `--out DIR`, a folder that does not exist yet). No build overwrites an
earlier one. The folder is made 0700 and the files 0600, whatever was there before.

- `comparison.html`, the page for the owner on a phone or a computer, and `comparison.md`, the same in text: the answer
  first, then each conversation with its turns in time order, their words, what you would have done and what happened
  side by side, dated, with a Check line where the facts given look inconsistent. These carry the customers' words,
  shown literally: escaped in the HTML, and in code spans and fenced blocks in the Markdown, so no link, image or tag in
  them renders.
- `counts.json`: numbers only, with no words, names, addresses or thread references.

It refuses to write inside the pack, which every company shares. Its terminal output and refusals name fields and
turn positions, never the words in them.

**Where the words go.** Customers' words stay in the company's own tools and folder: what you record in HappyToHelp
stays in HappyToHelp. Your drafts are the company's own words: the owner can read them in full in their Business. The
words, names and addresses of customers and prospects are not yours to carry there, including where a draft quotes
or greets one: they, the evidence, the comparison pages and their paths stay in this company's local `work/` folder,
outside the record's commits and out of Activity and session text (links and file locations the command prints
included). Do not upload the files or serve them over loopback.

`python3 -I pack/skills/compare-replies/compare.py drafts work/comparisons/evidence.json` writes your drafts alone
(every `reply`, `send`, `do`, `pass` and `hold` with words, with what each would have done, to whom by kind and
number, when, and your `why`) as `drafts-1.txt`, `drafts-2.txt`, … in a new 0700 folder, each one answer of at most
16,000 UTF-16 units; a long draft runs on into the next. It leaves out every mail address as `[address]`; each turn's
`from` and `mine.to`, the capitalised words of a sender's name or of a recipient given with an address, any name a
line greets ("Hi Dana,") and each text in `keep_local` as `[customer]`; and a customer's own sentence quoted from
that turn as `[customer's words]`. It writes each link's `://` as `[://]`, because the Business refuses an answer in
which a link is followed anywhere by `?` or `#`. Read each file before it goes: a customer's name, address or words
still in one goes in `keep_local` (a top-level list in the evidence), then run it again.

**Answering the owner.** When they ask for them in the Business, `request.reply` with state `done` and one file's text,
unchanged, as `words` (in an `--args @file` JSON) is the answer. A request takes one answer, so where there are more
files the last line asks for a new request, and each next request gets the next file. The owner reads it under Your
requests on their Overview, phone or computer, as plain text with its line breaks, below their request with your name
and the time; links are not tappable. Activity shows the same words on one line. Any member with the owner role can see
it, and the Platform stores it. The Business refuses an answer over 16,000 UTF-16 units, with a carriage return or other
control character, or with what looks like a key: read the refusal and fix the file. Where they have not asked, one
`account.post` line (200 units, no links) can tell them the words of your drafts are ready when they ask. Totals from
`counts.json` can go in any answer.
