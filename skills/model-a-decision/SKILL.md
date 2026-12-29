---
name: model-a-decision
description: Before a real choice (a price, a trial, an offer, a letter, an advert, hours, a hire), play two or three ways and doing nothing over weeks with this company's own numbers, save the forecast, and score it later against what came.
---

# Model a decision before you make it

Use it when a choice costs money or is hard to undo, or when you are about to say "this will bring more". One ordinary
session is enough; the code need not be read. It needs only `python3` (3.9 or later, nothing to install), reads and writes only the folder you name,
and sends nothing.

Below, `decide.py` stands for `python3 -I pack/skills/model-a-decision/decide.py`, run from the company folder, and `<record>`
for the company's record, the folder your prompt names. Each decision has its own folder there: `<record>/forecasts/<name>`.

1. **Count.** Read the company's own records for the numbers the choice turns on: who arrives each week, how many of them
   do the thing, how long it takes, what they pay, how many leave, what the act costs, what else it moves. Take week by
   week counts for at least the last 6 to 12 weeks, zeros included, up to today. Count a share only among people who have had
   the whole time to do it: a trial that ended last week has not shown yet whether it pays late.
2. **Write the steps.** `decide.py new <record>/forecasts/<name>` gives a `model.py`. Fill in the capitals and `NUMBERS`,
   then write `week()`: the steps from the act to money as they really go here. Any steps will do; there is no set funnel.
   `example/model.py` is a finished one, for a different business. Do not copy its numbers.
3. **Play.** `decide.py play <record>/forecasts/<name>` says what each way brings, how often it beats doing nothing, which
   unknown decides it, and what to count first. Then go and count that, if a record holds it, and play again.
   `decide.py play <folder> --if walk=0.25` answers "what if this number were so" and writes nothing.
4. **Save, before the act.** `decide.py save <record>/forecasts/<name>` writes a read-only forecast with its time, numbers and
   model, and `page.html`, the short page for the owner's phone. First put in `ADVICE` what you would do and why, the words
   that would be sent, and the day and count at which you would turn back. It stands at the top of that page; that page is
   the one they get, so write no second. Commit the folder. Put the look day in `week.md`.
5. **Act, once, and note the day it began.**
6. **Score.** On the look day count the same thing the same way:
   `decide.py score <record>/forecasts/<name> --did "<the way, in its own words>" --weeks 8 --came paid=5 people=61`.
   Say in `--note` what is still open, such as credits to come. The next forecast you play here shows how all the earlier ones did.
   Then put what you learned in `numbers.md`: what was a guess is now a count, and goes into the next model as one.
7. **Correct a score when its counts change later**, for late refunds or a counting mistake. Give the same way and weeks again, with
   `--correct` and the reason:
   `decide.py score <record>/forecasts/<name> --did "<the way>" --weeks 8 --came paid=3 --correct --note "2 refunds came after the count"`.
   - The first score stays as it was, and a dated `correction-….json` is added beside it. From then on only the corrected counts are
     used, each with what was first counted. Counts you do not name stay as they were, so name every one that changed.
   - Interrupted? Give the same command with the same words again. It adds nothing twice and writes the page again.
   - A newer forecast in the folder? Name the scored one with `--forecast <record>/forecasts/<name>/forecast-….json`.
   - The correction does not reach `numbers.md`, a model or a page made earlier. Change `numbers.md` and `NUMBERS` yourself, and play
     any choice that used the old counts again before you act on it.

A forecast, score or correction is in the folder whole or not at all, so a save that is cut off stops no other decision. Not sure
that it was saved? Look for its `.json` file, and give the command again if it is not there. A file ending in `.unfinished` was left
by a save that was cut off: nothing reads it, and you may delete it when no save is running. On Mac and Linux the record must be on a
disk that allows hard links. exFAT and some network drives do not: there a save stops with an error and nothing is saved.

## Marking the numbers

Every number says where it is from, and the page shows it.

- **Counted here**: `weekly([...])`, `amounts([...])`, `share(part, of)`. The tool works out the low and high from how much
  you counted. Never turn a count into a guess, and never round a small count into a sure rate. Counted few people?
  `share(1, 9, "...", outside=(0.04, 0.18))` leans on other firms until your own counts weigh more.
- **From outside**: `outside(low, middle, high, "who measured it, when")`. A published rate that was counted beats your own feeling.
  Start with `rates/online-software.md` or `rates/shops-services-adverts.md` beside this file: low, middle, high and where from.
- **Guessed**: `guess(low, middle, high, "...", find="where it could be counted")`. How people will react to something never
  tried here is a guess, whatever makes you think so. Your guesses about customers will be too kind: former
  customers played by an AI model came back 35 times in 100 when written to; real small companies win back about 7 (2 to 16).
  Set the low where little or nothing happens.
- **Known**: `exact(value, "...")`, for what is not in doubt, like a price on the page. A rate is never exact.

## What people forget in week()

- **Those who would have done it anyway.** Some ended trials pay late by themselves; some full-price buyers take the
  discount. Put them in every way, and take them away from the act.
- **What else it moves**: refunds, card fees, support hours, existing customers who hear of the new price, work that no
  longer fits in the week, people who wait for the next offer.
- **Time.** `s.later("due", people, 2)` for what comes weeks on. Customers go on paying and go on leaving after the look
  day, so `WEEKS` is longer than `LOOK`.
- **A bad stretch ends by itself.** We tend to act after poor weeks, and some of the recovery comes anyway. Count a longer
  stretch than the poor one.
- **Full is full.** Hours, stock and seats limit what is sold.

## Reading the answer

- **"Not told apart" is a good answer.** It says that the numbers cannot choose. Then take the way that is cheap and easily
  undone, or count what decides it. Do not narrow a guess until something wins.
- **Hard to undo, and it rests on a guess?** Put a smaller step first, one that counts the guess: a new price for 20
  customers before all 200, one month before a year. Play it as a way of its own, and advise the whole step only if the
  small one costs more than it saves.
- **If it says the company is too small to see it,** no trial will settle it. Decide on cost and on what customers say.
- Average and middle differ when a few plays win big. Say both.
- **Changing the model after the act is a new forecast**, not a mend of the old one. Saved files are never edited.
- **What the history says about our ranges** rests on one count a decision: `MEASURE`, on its look day. Earlier looks are shown as
  progress only, and it takes 5 decisions before it says that ranges are too wide or too narrow.
- Scoring tells you whether your numbers were honest, not whether the act worked. A before-and-after is not proof. Giving it to
  every second person is.

**A switch from an old service to a new one?** Fill in `SWITCH` in `model.py` as `switch.py` shows; `save` then also writes
`switch-preview.json` in the form the owner's Switching page reads. It sends nothing. The page refuses a sentence over 300
characters: `python3 -I pack/skills/switch-services/preview.py check <file>` finds it, and you shorten it in the file.

No names, addresses or customers' words go in here: counts only.
