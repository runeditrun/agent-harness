# Company pass policy

The runner and its PreToolUse hook use the active company folder. Optionally put `pass-policy.json` there to give the
guard the machine-checkable details from the company record:

- `untouched_hosts`: hosts the pass leaves alone. Names include their subdomains.
- `read_only_hosts`: additional old tool domains with GET and HEAD access only.
- `write_hosts`: if present, exact hosts permitted for direct HTTP writes.
- `protected_paths`: absolute host-owner paths to protect from edits.
- `protected_tree_patterns`: regular expressions matching capture or checkout directories the pass never lists, moves or
  removes as a group. Use exact paths for authorised child data cleanup.
- `tools`: object keyed by tool id. Each value can have `runbook` relative to the record folder, `references` identifying
  the tool's checkout or Worker in deploy commands, and `move_markers`. A move marker is an absolute or company-relative
  path. A present file is active until its final line starts with `end `. Reuse the same marker across the move and its roll.

Keep policy, settings, the harness checkout and the scheduler outside a pass's writable configuration. The command guard
checks direct tool calls. On a shared host the sealed launcher or a dedicated user still provides process and filesystem
isolation. The Business and application doors remain the authority for actual grants and resource scope.
