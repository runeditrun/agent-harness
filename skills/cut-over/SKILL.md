---
name: cut-over
description: Move a name the company's customers already use onto its new tool, on the owner's yes for that exact plan, with a way back.
---

# cut-over

A name customers already use (DNS, a Worker route, a custom domain) moves only through
[`cutover.py`](cutover.py). Only the owner may apply or restore the move. Respect provider and access
limits during preparation. Use `--help` for each step.

1. `plan` reads the live name. `rehearse` moves a disposable copy and back.
2. For a grant-bound plan with a passed rehearsal, `ask` drafts one Today decision with the access needed.
   Before using the printed report command, complete `because` in that same file. Give the owner the
   full [Switches](../manage-on-schedule/SKILL.md#switches) explanation, including what didn’t come across.
   Leave the sealed `plan`, `class`, `request_id` and all other fields unchanged. Report that file with
   `--need @<file>` only when Switches allows.
3. Only on the owner’s own Yes to this exact plan, `apply` moves the name and checks it at the edge.
   A failed check puts it back. The owner can use `restore` to go back without a new Yes.

Keep the old tool readable for a month after.
