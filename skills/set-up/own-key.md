# The owner's own key for their agent

Usually the Business signs every pass into a tool. An owner can keep that to themselves: in HappyToHelp they make a key for their
agent, and it stays on their computer. Use this page where they want that, or where HappyToHelp lets the Business only ask
(`business_may_only_ask`).

## What the owner does

Tell them these steps in your own words. Never ask for the key, and refuse one pasted in a chat: have them stop it and make another.

1. In HappyToHelp, open **Agents** and set the rules for what an agent may do. Without rules it refuses every call. HappyToHelp's
   `docs/keep-your-desk.md`, "With your own key", has a text to paste.
2. Under **Your own agent**, make a key: a name, **Look and work**, and up to 90 days. It is shown once. Making one asks them to confirm
   who they are, with their password, a second step or an emailed link.
   Where HappyToHelp lets the Business ask and also bring the words of a request, pick **Look, work and ask** if it is offered:
   with **Look and work** such a request never reaches Today.
3. On the computer where the agent runs, open Terminal. Type `cd ` with a space, drag the company folder onto the window and press Return. Then:
   `pack/own-key happytohelp`
4. Paste HappyToHelp's address, then the key. The key does not show. The command tries it, saves it, and says what the agent can do with it.

The agent uses it within half a minute, and rules they set later within two. No restart and no change in the Business are needed.

**To end it:** press **Stop** beside the key in HappyToHelp. That works at once, also with this computer off.
`pack/own-key happytohelp --remove` takes the copy off this computer. After that the agent goes by the Business's access again, where
HappyToHelp still lets it in.

**Before it runs out,** make a new key under another name and save it the same way. It replaces the old one on this computer only. When
`pack/own-key` says `Saved` and lists what the agent needs, first answer what still waits under **Agents**: Stop drops what the old key asked
for. Then press **Stop** beside the old key, checking its name and the day it was made.

**A separate Claude client** gets a key of its own. `pack/own-key` neither sets it up nor needs the key page's **Claude Code** command. Run
that command only if it asks for the key at a hidden prompt. An older one has the key in it, where other programs and the terminal's
history can pick it up. If they ran that, have them stop its key.

## What it does and does not do

- The key is in `creds/own-keys/happytohelp` in the company folder, readable by that user of the computer only. `door-call.py` and the
  starter send it to HappyToHelp's own address and nowhere else. It is never in a prompt, a log, the record or the Business.
- While it is there, nothing goes by the Business's access, also when the key fails. When it ended, opens too little or finds no rules, the
  starter puts one step on Today with what to do, and takes it off when the key works.
- It is no wall against the agent on that computer: the pass guard refuses a command that names the file, and an agent that set out to
  could still read it. What the key opens, the rules in HappyToHelp and **Stop** are the real limits.
- A Zendesk or Freshdesk they keep needs HappyToHelp 0.4.132 or newer, and a key made after that update.
  Up to 0.4.138 a Freshdesk connects only with an administrator's key; from 0.4.139 a plain agent's key is enough.
- Where HappyToHelp lets the Business only ask, take 0.4.139 or newer: before it, an answer held for the owner's yes is not sent after
  that yes. One an older version already holds stays stuck: write it again in other words.
- **Look and work** never sends to a customer, publishes or changes settings: the owner sends the draft. A call their rules hold waits for
  them in HappyToHelp under **Agents**.
- **Look, work and ask** can also write an answer to a customer. It waits for the owner's yes, unless a rule they saved in HappyToHelp
  lets it go. Read those rules before the first one.
- Stop in the Business ends the sessions on this computer. The key itself lives on until it is stopped in HappyToHelp.
