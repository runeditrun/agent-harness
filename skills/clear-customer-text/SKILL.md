---
name: clear-customer-text
description: Once a mailbox or desk is disconnected, or before the company stops for good, tell the owner what customers' words still lie on this computer and clear them on their yes.
---

# Customers' words left on this computer

Disconnecting ends the reading. What sessions read before stays in the company folder: each session's transcript in
`passes/` and its own files in `work/<pass id>/`, which go together 30 days after their last line, and everything else in
`work/`, which nothing deletes. A session folder stays too while the record names it or a repository lies in it.

1. `python3 -I pack/skills/clear-customer-text/clear.py` counts them, says what has to stay and why, and deletes nothing.
2. Tell the owner the same day and ask once, as a `decision`: "The mailbox is disconnected. 14 session transcripts and 9
   work folders with customers' mails are still on this computer. Shall I delete them? It cannot be undone." Name what
   would stay, and say that the copies in a tool, such as HappyToHelp's, are deleted there.
3. On their yes, and only then, the same command with `--clear`. What it keeps goes too with `--also work/<name>`, once
   its work is done and their yes named it. Then tell them what is gone and what is left: this session's own transcript,
   for one, goes after its 30 days.

Before a company stops for good, do this first: after Stop no session runs. The owner can still run the command
themselves, with the company folder's path after `clear.py`. Give it to them in full.
