---
name: cut-over
description: Move a name the company's customers already use onto its new tool, on the owner's yes for that exact plan, with a way back.
---

# cut-over

A name customers already use (DNS, a Worker route, a custom domain) moves only through
[`cutover.py`](cutover.py). Only the owner may apply or restore the move. Respect provider and access
limits during preparation. Use `--help` for each step.

1. `plan` reads the live name. `rehearse` moves a disposable copy and back.
2. Follow [Switches](../manage-on-schedule/SKILL.md#switches) for the recommendation. For a grant-bound
   plan with a passed rehearsal, `ask` writes the one Today decision with the access the move needs.
   Report it with `--need @<file>`.
3. Only on the owner’s own Yes to this exact plan, `apply` moves the name and checks it at the edge.
   A failed check puts it back. The owner can use `restore` to go back without a new Yes.

Keep the old tool readable for a month after.
