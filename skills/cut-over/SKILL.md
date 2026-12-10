---
name: cut-over
description: Move a name the company's customers already use onto its new tool, on the owner's yes for that exact plan, with a way back.
---

# cut-over

A name customers already use (DNS, a Worker route, a custom domain) moves only through
[`cutover.py`](cutover.py), and only on the owner's yes. Run it with `--help` for each step:

1. `plan` reads everything live at the name; `rehearse` moves a disposable copy and back.
2. Once everything behind the move works (the new tool's mail, the old records moved in, what the site must add),
   `ask` writes the one Today decision for that whole plan, with the access it needs; report it with `--need @<file>`.
3. On his yes, `apply` moves the name and checks it at the edge; a failed check puts it back.
4. `restore` is the way back and needs no new yes.

Keep the old tool readable for a month after.
