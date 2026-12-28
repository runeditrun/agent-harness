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

**Before it runs out,** make a new key under another name, with the same choice. To HappyToHelp it is a different agent: a rule set for just
the old one does not pass to it, so it may do less, or more. This computer uses the old key until step 3, so check first:

1. **What may a new agent do?** Where keys are made, open **What this opens** under the choice. It leaves out rules for one agent and gives
   no answer for reading. Then look for `"agent"` in the rules: **Agents**, **Edit policy document**, or the Business where it manages them.
   `/agents/api/keys` at HappyToHelp's address lists each key's name with its `agent`, never the key.
2. **Is there a rule for the old one?** The owner decides whether the new one gets it too. If so, they make the key and leave that page open,
   as it shows the key once. In another tab they add a copy of the rule with a new `id` and the new key's `agent`, and save. Leave the general
   rules alone: loosening one loosens it for every agent.
3. **Switch.** Make the key if step 2 did not, and run `pack/own-key happytohelp`. At `Saved` the new key is in use, on this computer only,
   before what it can do was tried. `It can` then goes by the key's choice, not by the rules. If the agent may do too much, press **Stop**
   beside the new key: `--remove` could let it in by the Business's access.
4. **End the old key** once the new one does what the agent needs. First answer what still waits under **Agents**: Stop drops what the old
   key asked for. Then press **Stop** beside the old key, checking its name and the day it was made.

**A separate Claude client** gets a key of its own, and is a new agent too: do steps 1 and 2 for it. `pack/own-key` neither sets it up nor
needs the key page's **Claude Code** command. Read that command on the page before copying it. The safe one says `Paste key (hidden)` and
nowhere contains the key shown above it. If the key is in it, do not paste or run it: other programs and the terminal's history can pick the
key up. Stop the key made for this client, and wait with the client until the page gives the safe command. If they ran the other one before,
have them stop that key.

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
