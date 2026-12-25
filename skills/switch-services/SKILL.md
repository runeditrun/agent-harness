---
name: switch-services
description: For each outside service the company still runs on, show the owner on the Business's Switching page what the new tool would have done over recent real days beside what the old service did; do the switch when they press Switch, and put the old service back when they press back.
---

# Switching a service to one of the company's tools

Before an owner lets a new tool take over a job, they ask one thing: what would have happened if it had been doing the
job already? The Business has a page for that, Switching: one document per service, with a Switch button beside it.
You write the documents, and their press is your go.

It is good when the owner can decide from the page in a minute, and nothing that happens after the switch surprises
them. A partial comparison sent today beats a full one next week: send what you have, say what it leaves out, and send
it again when you know more.

`switch.read` shows every service, its newest document, a press that waits and what was reported since.
`switch.report` sends or replaces one document (`rer business call switch.report --args @<file> --json`),
`switch.progress` says how a switch is going. `rer business tools --json` has their fields.

## Find the services

List every outside service that still does a job one of the company's tools does or could do, whether the tool stands
beside it or not started yet, but none that a `wanted[].owner_rule` keeps in charge. The handover, `installations.list`,
`tool.primary.read`, the record's `tools/` pages and
the connections name some. The rest show in what the company really runs on: its DNS and mail records, the settings
and code of its site and apps, its invoices, the addresses in its own mail. One service can do several jobs (a monitor
that also pages people, a helpdesk that also answers by itself), and the switch takes over each of them or leaves it
behind. Services feed each other too: a monitor rings nobody without its pager. The owner may press one and not the
other, so plan each switch to work alone (the new monitor rings whichever pager is in use), and find what else feeds
the service you are replacing.

A service you have not compared yet can go on the page at once, with `basis` null, so the owner sees it and can press.
Then compare in the order that helps the owner soonest.

## Compare

Read the old service's own record for the last 90 real days, or as far back as it keeps them, through the access the
company already has. Only read: nothing in the old service changes before the press.
[old-services.md](old-services.md) says which endpoint gives the history of common ones and what it does not hold. If
you cannot read it, an export the owner downloads or a read key is a need to ask for, and the rest of the work goes
on.

Then work out what the new tool would have done, with the best evidence there is, and say which it was:

- **`side_by_side`**: both really ran. Pair their own records over the days both were running.
- **`replay`**: the old history run through the new tool. Many tools can do this themselves without reaching anyone:
  look for it in `door-call.py <tool> list`. Its answer has the document's parts nearly ready, but it does not know
  what it got wrong: read what it would have sent or done, case by case, against what the old service or a person
  really did.
- **`forecast`**: you reasoned from the tool's present settings about each old case.

`basis` names the evidence most of the cases have. If a few cases have weaker evidence, say which in `not_compared`.

**Look hardest for where the new tool does worse.** The owner knows why they want the switch; what they need from you
is what it would have cost them. An outage only the old monitor saw. A person the old pager rang who is not in the new
rota, or has no number there. A subscriber who never came across, or one who had unsubscribed. A reply that should
have waited for a person. Something the old service does that nobody wrote down. Explain each one down to its cause
and fix the causes that are yours now. Then run the comparison again if the tool can. If it cannot, the counts stay
what the record showed, and the example's `note` says what you changed since: a miss you expect not to happen again is
still a miss that happened.

Things that make a comparison wrong without looking wrong:

- **Times.** Each record has its own zone, and some give a clock time with none. Settle each list's zone from a fact
  both hold before you pair anything, and write UTC in the document. Who was on duty follows the rota's own zone and
  handover hour, not the date.
- **Different days.** A day on which only one of them was running, or a check that was added later, is not a miss.
  Count only what both could have seen and put the rest in `not_compared`.
- **The same thing twice.** Flapping, retries and several alerts for one incident: say what one case is and count both
  sides that way.
- **Silence.** No row in a record can mean nothing happened, or that it was not recorded, had been deleted, or that
  your read stopped at a page limit. Find out which. What the service does not give, the company's own mail from it
  may.

`python3 -I pack/skills/switch-services/preview.py pair old.json new.json` pairs two lists of dated events and counts
matched, missed and extra, with the delay of each; it warns when one list looks shifted by whole hours. Read what it
did not match yourself.

For support replies and outbound messages, `pack/skills/compare-replies/SKILL.md` has where the cases are recorded and
how to judge them. The totals and the telling cases from there become this document.

## Write it

`preview.py template` prints an empty document and `preview.py check FILE` finds what the page would refuse or the
owner could not use. The fields, `rer-switch-preview/1`, are plain text: sentences up to 300 characters, an example's
sides and note 240, a measure's 80:

- `key` stays the same for good (`[a-z0-9-]`, up to 60). `job` is its name in two or three words ("Support inbox"),
  the ones `tool.primary.read` has for it if it has any, with no link or mail address. If `switch.report` answers
  `recorded_jobs`, send it again in those words, and the two become one line. `from` {name, address?} is the old service; `to` {name,
  product, address} is the row in `installations.list`.
- `now`: who does this job today, in one sentence.
- `basis`, `period` {from, to}, `ran_at` (from the clock, `date -u`), `cases`: what you looked at. All UTC. `cases` is
  a whole number.
- `headline`: what the owner would have seen, the bad with the good, in one sentence short enough to say aloud: "Of
  212 conversations, 171 would have had an answer within five minutes, and 9 would have been answered wrongly."
- `measures`, up to 8 {label, old, new, better}: short strings, null where not known. `better` is `old`, `new`, `same`
  or null.
- `examples`, up to 12 {at, title, old, new, better, note?, url?}: real cases, the worst for the new tool first.
  `note` gives the cause and whether it is fixed. `url` is a page on the host of `to.address` or `from.address`.
- `not_compared`, up to 6 sentences: what this cannot show.
- `change` {steps, steps_done?, notices, sends, minutes}: what you will do (up to 8 steps); who will notice what; what starts
  reaching real people, or null if nothing does; how long it takes. After it the new tool does the job for real, and
  the old one has stopped or the owner knows how long both will speak. Recording a new main tool while the old one
  still does all the work is no switch. `steps_done` has one true or false per step, in the same order, true only for
  what you have checked. Send the document again with it after the switch and whenever a step is finished; without it
  the owner reads that you have not said which steps are done.
- `needs`, up to 6 {words, who, done, page?}: what the switch still waits for, and nothing else. `who` is `owner` only
  for what only they can give, such as an account, a payment, a person's details or a right you do not hold in the old
  service, with the exact act in `words` and, in `page`, where they do it. Everything else is `manager`, and is yours
  to do now. `done` is true or false.
- `back` {steps, minutes, until}: how the old service takes the job again (up to 6 steps), and the UTC time until
  which you keep it able to: a week or two after the switch, unless the company has said.
- `url`: the page with every case, in the new tool or the old service (the same two hosts), or null.

Customers' words, names and addresses stay in the company's own tools and your `work/` folder, a business customer's
name too: "a hotel's night manager", "a clinic", everywhere in the document and in what you report. An example
describes the case ("A customer asks why they were charged twice"), and its `url` opens the real one.

Write for someone who has never seen either tool's settings. Every number in it is one you can trace to a case.

Send it again when something that would change the answer has changed: a setting, a rota, a version, a need met, or
many more days. That leaves a press as it is.

## When the owner presses Switch

That is the go, for all of it: an approved decision, whose id is `press.id`. Do not ask again. Read `switch.read`
before each step, since the owner can withdraw or press back while you work.

1. `switch.progress` `started`, with one sentence.
2. Finish what is missing. The owner may press before everything is ready, even before you have compared anything:
   look for what would go wrong, fix it and carry on.
3. Do the steps. Before each change write down exactly what was there (the DNS value, the forwarding address, the
   setting) in the tool's page in the record: a later session may have to put it back, and nothing else will remember
   it. Keep the old service able to take the job back. If one part waits for something only the owner can give, ask
   for that alone and switch the rest today. That part stays with the old service, or a named person does it by hand
   where your access there only reads, so nobody it reaches is dropped meanwhile. The page says who is still served
   the old way.
4. See the job really done on the new tool: a real message answered, a real failure noticed and the right person
   reached, a real subscriber on the list. Settings that look right are not proof. Where nothing real comes by itself,
   cause something harmless (a test page, a message of your own, a check aimed at an address that fails), and say in
   `done` that the first real one is still to come.
5. `tool.primary.set` with the old service as `prior`, retained through `back.until`. Then `switch.progress` `done`,
   naming that act, with a sentence that tells the owner what does the job now and until when they can go back.

`stopped` is for a switch that cannot be done at all, or that went wrong: the job stays with, or returns to, the
service that does it properly, and the sentence says why and what would let you try again. A wait is not a stop.

Keep the old service paid for and set up until `back.until`, and watch the new one over the first days for what the
comparison warned of. Closing the old account is a later, separate step.

## When the owner presses back

Put it back first and explain after: `back_started`, the steps, a check that the old service is really doing the job,
`tool.primary.set` with `reverse` and the reason, `back_done`. The new tool keeps going until the old one has the job,
so there is no gap, and then stops. Bring back what arrived meanwhile: open conversations and notices, new
subscribers, and above all people who unsubscribed. Where your access to the old service only reads, put one short
list of what to enter there in the document's `needs`; it does not hold up putting the job back. Then say what went
wrong and what would have to be true to try again.
