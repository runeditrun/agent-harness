# Business starter

The company computer's one scheduler. It reads the Business handover every 30 seconds without a model, runs the set-up
session until set-up is done, then starts the company's general manager (`skills/manage-on-schedule/run-pass.sh`):

- when the time the manager chose comes. The starter saves the UTC time on the first line of
  `<record>/next-session` as `nextWakeAt` in the snapshot. An early session keeps that appointment even if it
  falls due while the session runs. A short message session can bring it forward. Only a successful full manager
  session that writes a new time between a quarter hour and a week from the end can postpone it.
  With no appointment pending, a missing or stale time means a day after the session started. The starter bounds
  new times to a quarter hour through a week from the end by its own clock.
- when something changed: the owner's answer, request or standing direction, new Business work, access or choices, a
  release answer or an rer update. An unchanged input never wakes it twice, and every queued change rides on the one
  session about to start. A yes to a call that a tool held, which the tool then carried out, starts none: a Business that
  keeps `independent_owner_answer_at` moves that time for every other answer, and the starter goes by it (without it, by
  the `owner_answer` wake, which every answer moves). A session with more to do after such a yes writes
  `waiting <approval id>` in `next-session`. `starter-events.json` keeps the id under `waits` until the yes, which then
  starts a session;
- when a tool's address does not answer (looked at every five minutes) or its agent door is closed, and it is still so at
  a second look at least a minute later, just before the session would start (`alerts.mjs`). What was over by then, and
  every recovery, starts none: the wake line of the next session names it, with its times. If this computer cannot find a
  public address for any tool hostname, health is unknown for those tools. Tools reached by IP address are checked as
  usual. If a check still finds no names at least ten minutes later, the manager gets one session to investigate whether
  this computer or a tool domain is at fault. A shorter gap waits for the next session. A tool that failed three times
  in a day, each time over by the next look, starts one session that says so, at most once a day.
  `starter-events.json` keeps all of these under `alerts`;
- when a person outside wrote and nobody has answered: a customer's message in HappyToHelp, mail HappyToHelp holds aside
  because nothing proves its sender (as with mail forwarded from an old mailbox), or an inquiry from the website's form in
  Pane. It starts at once. Within five minutes of the last such session it waits until nobody has written for two minutes,
  and at most for those five, so messages close together do not make a session each (`people.mjs`). HappyToHelp's own list
  is read every minute: ten seconds after HappyToHelp's own look at a desk kept elsewhere, once a message has shown when
  that is; at once when the handover says it reported a customer; and after a failure in one, two, four and then five
  minutes. A day of these looks is about a quarter of the five million rows read and a third of the hundred thousand written
  that the tools share on Cloudflare's free plan. The other lists, and HappyToHelp's where it does not offer
  `outside.list` yet, are read every three minutes, every four with two such tools and every twelve with six (and Pane's
  less often above a thousand inquiries). Each is read again just before the session starts, unless this turn did. Each
  message wakes once. One that came during a session and is still unanswered when it ends gets a session of its own. What waited at the very first read of a list wakes nobody, nor does spam, automatic or
  imported mail. In the tools that setup left, only what came before setup ended counts as waiting then: who came after it
  is heard, however late the first read is (`firstWatch` in `starter-events.json`). The wake says where each waits, by id,
  never a person's words, and so not whether it is a question or a request to stop. The session reads them all first.
  `starter-events.json` keeps the ids under `customers` and
  `inquiries`. Mail in a mailbox no tool receives wakes nobody. The manager reads it in its own sessions where it can.
- when a person outside did something in any other tool that says so: the starter asks each installed tool, at its
  start and every hour, whether it offers `<tool>.outside.list` (`outside.mjs`), and reads it as often as the other
  lists above where it does. No tool is named for it here, and one without it is asked nothing else. One not paired yet is
  asked less and less often, down to every two hours, until a session has ended well: each refusal is a line in the
  owner's Activity. One the owner has not added yet is asked every two hours, wakes nobody, and is asked at once when their
  choice changes. HappyToHelp and Pane move to it by themselves once they offer it, with the ids already known. The
  tool says of each event whether somebody must act. Somebody who wrote or asked to stop starts a session as above. A
  sign-up, booking or payment that waits does too, but at most once an hour, the first at once. What the tool dealt
  with itself (a returning client's booking, a renewal) starts none: it stands in the next session's wake line, or in
  a session of its own once it is a day old. `starter-events.json` keeps each tool under `outside:<tool>`, and
  `starter-watch.json` says under `offers` which tools offer the read;
- when Run Edit Run names a fault that matters in a version that runs here (`urgent.mjs`). Every quarter of an hour the
  starter reads one small public file, https://runeditrun.com/agents/urgent-faults.json, without a model and sending
  nothing about the company, and compares its versions with the tools `installations.list` shows, the company's rer and, on
  a desktop, the harness by the rer its helper came with. A row that says `"touches":"all"` hits every company on that
  version and wakes one session once, whatever restarts. No tool reports more than its version, so any other row wakes
  nobody: it rides on the next session (`urgent` in `starter-events.json`), as does what the file said at its first read. The
  file only wakes and tells: a release is still taken by its signed notice. A file that is missing, unreadable or wrong
  in one line changes nothing. A tool's ordinary release wakes nobody (see `releaseIntake`): the manager takes those
  about once a week (`skills/release/SKILL.md`);
- when something the manager would look at again has changed (`looks.mjs`), so that a look which finds nothing costs no
  session. The manager names a read under the time in `next-session`, `look {"name":"<call>","arguments":{…}}`, up to five.
  In a help desk the owner keeps through HappyToHelp, their rules for the agent are looked at unnamed, and so is the team's
  answer to a question the agent left on a ticket that still waits, which starts the short session that a customer's message
  does. Each is made every ten minutes and before any session, and wakes when two reads two minutes apart show the same new
  answer; only a call that the tool marks as reading is made. The starter keeps a fingerprint of the answer (`looks` in
  `starter-events.json`), never its words. After a manager's session a named look starts afresh, because its own work changes
  what it sees: what changes between its last read and that look, most often within a minute, wakes nobody. A look that cannot be made six times in a
  row, about an hour, starts one session that says so, since that is not the same as nothing new. So does the kept help desk when
  its tool answers and cannot read it, and an answer that differs at every read;
- beside any other session, under its own lock, for a tool event: an Uptime check down, an Oncall alert or incident, or a
  new or regressed Spool issue (`tool-events.mjs`). Each wakes once, after a second look as above. One that is over by
  then, or an open incident whose source recovered, waits for the manager's next session. One still open wakes up to seven days after it
  began, so a computer that was shut over a long weekend still hears of it; what was already open more than a day before
  the very first look wakes nobody.

Where the owner keeps a key of their own for a tool (`pack/own-key`, `skills/set-up/own-key.md`), every look at it and every
`door-call.py` goes by that key and never by the Business's access (`own-key.mjs`). A key that ended, opens too little or finds
no rules starts no session, and neither does a tool that lets the Business only ask while no key is kept. At the second look
that finds it the owner gets one step on Today, in a `waiting` session `own-key-<tool>-<time>`. It ends when the tool can be
read again.

A company new to this harness (a first connection, a finished set-up or a snapshot from an earlier pack line) has a
session due at once. A newly installed pack rides on the next session about to start and starts none by itself.

Stop ends a session at work. Under Pause (`starts_paused` in the handover, `pause.mjs`) one at work finishes and is
closed as usual, and none starts. The starter goes on looking every 30 seconds and keeps what comes in, so one session
takes it up within seconds of Resume.

Each session's prompt lists the manager's own skills and tools from the record's `skills/` folder: each
`skills/<name>/SKILL.md` by its `description:` line, and every other entry by name. The manager adds to it; nothing else
writes there.

Every scheduled session runs under the pass guard (`skills/manage-on-schedule/pass-guard.py`), which keeps only what a
command can break by itself: key values stay in the key store and another company's folder stays its own; nothing
schedules work outside the starter or signals a process that is not the session's own child, and the pack and the
runner's files stay the runner's (so Stop ends it); the owner's own acts (payments, provider sign-ins and approvals,
passwords, new keys) are left to them; what `company/excluded-sources.json` keeps off limits is not reached, and words
to people go through the company's tools, never straight to a sender's API. Each refusal says what to do instead.
Everything else goes through the Business and the tools' doors, which apply the company's signed policy to every act.

Where customers' messages, in HappyToHelp's own inbox or in the help desk the owner keeps, are all that woke it
(`messages.mjs`), the manager starts small: `roles/customer-messages.md` stands in for the CLI's own prompt, a shell for
its tools, and the prompt has the owner's current words, their rule and workflow for each tool (`open-now.mjs`; what does not fit is named, never cut),
`company.md` and one command that reads every waiting message.
It goes on as the full manager where a message needs more than an answer. Anything else that wakes the company at the
same time makes it an ordinary session, and what an ordinary session is told (what failed, a new installation) waits for
the next one.

Every scheduled session runs on its Claude connection's own model at high effort, or medium for messages alone and for setup (`routes.py`): the company's launcher
settings name the model (company.env `CO_MODEL`), so it moves between passes without a new harness. A route never
changes a home or billing. Claude always comes first: a Codex connection takes a session when every Claude one is at its
limit, or at a company with none.
`passes/routes.log` records each session's model and effort, the model the CLI reported it ran, and any substitution.
Each session's whole transcript, customers' messages it read included, is `passes/<time>-<agent>.log` in the company folder
(setup's is `passes/setup-<id>-<agent>.log`). The next session deletes it `keep_days` after its last line, unless it was cut
short and its work still has to be finished (`transcripts.py`). The session's own folder, `work/<pass id>/`, goes with it,
but stays while a page of the record names it by that path, while anything in it is newer than `keep_days`, and where it is
a link, or holds a repository or a file from before `work_since`. The rest of `work/` has no limit. The number, 30 at first,
is in `passes/transcripts.json`, which the first session on this pack writes. `since` and `work_since` are the time of the
first session that kept each rule: no transcript or folder from before it ever goes. A number or time that is odd deletes
nothing. To see or clear all of it at once, after Stop too: `python3 -I pack/skills/clear-customer-text/clear.py <company
folder>` (deletes only with `--clear`).

On a desktop the agent runs unsealed and asks nobody (Claude's `dontAsk`): it may use the tools `agent_pool.py` lists in
`DESKTOP_ALLOW`, which the owner approved at Connect, and is refused any other. Deny rules in the person's own Claude
settings outrank that list. The pass guard covers scheduled sessions, not setup.
Codex works inside its own sandbox there (`codex_access.py`): it may write in the company folder and the temporary folders,
and use the web. What the person, the folder or an administrator has set in Codex for its sandbox, network or approvals
stays as it is. So a Codex kept read-only or off the web by its owner cannot do a session's work.
A setup closed for having reported nothing (below) says that Codex is set to only read files where Codex gave that as its
setting and the call that setup begins with was refused for it. In every other case the words stay general.

A company's pack can keep sources off limits in `company/excluded-sources.json`: `hosts` (DNS names and their
subdomains), `paths` and `literals` (names matched inside a path or an address, never in prose), `relay_keys` and
`relay_paths`. Keep the file private and free of secrets.

Set `releaseIntake` to `immediate` for a company that tries releases first to also wake on verified releases
(`release-watch.py`, which checks the publisher's signed notice and its proof runs) and on publisher `release-answer`
lines matching held releases. A release the watcher dispatches is taken only on a current launcher, checked under the
pass lock. A changed catalogue listing wakes a session too, unless every changed row is a newer version that a session
already finished or holds at that revision (`passes/release-dispositions.json`).

Setup and every other session share the pass lock, `passes/.lock`. Setup holds it as a link to `passes/.lock-setup`, and
its holders keep an exclusive flock on `passes/.lock-owner`: the starter, and the setup group's leader, which ends what
its agent left in the group before it ends itself. A starter lost during setup leaves the lock held for as long as that
group runs; a later starter lets it go once the Business has a finished setup, or else takes it over and starts setup
again, once the setup's process group, which `.lock-owner` names, has no member left. Every setup start names in
`supersedes` the newest unfinished setup session of the handover it just read, or `''` when there is none, and an agent
starts only once the Business has kept that mark, so the Business keeps one finish whatever lands late. Its brief says
an earlier attempt may have done some steps, so it looks before each. The Business answers a kept start with
that report's own id (`report`). An attempt that ended while that very report is still its newest is closed as `stopped`
at once, bound to it (`if_newest`), so any other report stands, an agent's own `started` too. A Business that gives no id
gets no such close. What starts next, and when, does not change. Against a Business without `supersedes` no setup
starts. An empty folder there (a runner's lock, or an older starter's) is never cleared by the starter.
`run-pass.sh` names its own lock in `passes/.lock-holder` and keeps a flock on it, so the session after a power cut or a
forced restart takes over what the last one left. An installer's folder there is named nowhere and is waited for.

Start it with `node starter/main.mjs <settings.json>`; `rer join` installs it as a user service. The settings name the
company folder, this harness, `node`, `rer`, the Business origin, the agent connections (`agent`: Claude or Codex,
each with its home and model). Sessions skip homes still at quota, pass over one nobody is signed in to, and
go on with the next. When every connection is at quota, the starter starts nothing and says so once, with the time work
starts again: in the setup session the limit cut short, or else in a `waiting` session of its own. A session cut in the
middle leaves `passes/.cut-<seat>.json`; while that is there, the starter starts another that goes on from it as soon as a
connection has room, also where what woke the first is over by then. When none with room
is signed in it says that once too, in `agent-signed-out-<time>`. While that stands, and only then, the starter asks
those agents every minute or so, without a model (`sign-in.mjs`), and finishes that session once a provider answers for
the plan signed in to; work that waited starts at once. The agent's own word that somebody is signed in is not enough,
since it outlives the sign-in. Where the provider gives no such answer (an API key, a Claude Code before 2.1.318, a
sealed Codex), a session that works finishes it, two minutes after its start or at its end.
When three sessions in a row fail, setup's included, the starter files one fault for `harness` with the Business, which Run
Edit Run reads: how many, their exit codes and since when, with no path, name or word of the company's (`stuck.mjs`). It
is a further line of the session that failed, in the state it ended in, so it adds no session. The first session that
works says `Sessions run again on this computer.` the same way, which ends it. `starter-events.json` keeps the count under
`failing`, so a restart neither forgets nor repeats it. A plan at its limit, also when it cuts a session short, a
signed-out agent or a busy lock is no failure.
The settings also name the `env` every child gets. On macOS, `python3 -I starter/seal.py <settings.json>` starts it
sealed: it sees only its company's folder, and of each agent connection its sign-in alone. In a Claude home that is the
managed policy files, this company's conversation folder and the locks Claude holds to renew the sign-in. A Codex
connection's `home` is `<company>/.seal/codex-<name>` and its `auth` the host's `auth.json`, the one file of that Codex
home the seal opens (Codex renews it there).

Managed companies keep one rer in `sandbox/rer`. Desktop companies select their launcher through
`.rer-home/data/rer/current` and retain the immutable version that runs the system service. The manager asks for a newer
rer in `work/rer-update`; the starter verifies the registry signature and installs it between sessions
(`rer_update.py`). A sealed starter restarts for the install. On desktop, the previous selection remains available and a
failed activation restores it.

Tests: `npm ci --prefix starter/fixtures --ignore-scripts && node --test starter/*.test.mjs`.
