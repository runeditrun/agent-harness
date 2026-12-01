# Sealed sessions

For an operator who runs many companies' agents on one computer, Run Edit Run's own among them. A company's own agent on its
own computer does not need this page: its access is its Business connection or its person's own accounts (`AGENTS.md`, "Your
access").

The operator keeps each session to one company's access, so that nothing one company granted reaches another company's work, and
nothing of the operator's own reaches either. Its hand-over carries an `access` block (two paths: the company's key store and its
route table) and its keys are used through the operator's vault command, `creds` (`creds list`, `creds has NAME`,
`creds run [TARGET=]KEY -- command`), which masks each value and refuses (exit 125) a key the table does not route.

Whoever starts a session (strategy starting a role, or a person starting an agent by hand) starts it this way, and every session
checks it before any other work.

- **Access comes in the environment.** `ORCH_CREDS_STORE` and `ORCH_CREDS_ROUTES` are set to the two paths in `handover.json` `access`, and `COMPANY_HANDOVER` to the hand-over's own path, before the session starts, so every child shell inherits them. No file to source, no line each command must remember. With no `access` block they are set to an empty store and table: no grants.
- **No other login is in reach**: no provider CLI logins, git with no system or global config and no credential helper (`GIT_CONFIG_NOSYSTEM=1`, `GIT_CONFIG_GLOBAL` to an empty file, `GIT_TERMINAL_PROMPT=0`), no ssh agent or identity, no browser profile with sessions, no other company's or the owner's own store. Best is a separate OS user, container or VM. Sub-agents start the same way, never wider than their parent.
- **Nothing outlives a session.** A session never schedules work that outlives it (a login item, a launch agent, a cron line) and never changes the pack or the code that starts it; a change to either is a patch in its work folder for a person to review and apply.
- **The first check**, before any work: both variables are set and equal `access`; `creds list` answers from that table; every provider CLI on the path (`gh auth status`, `wrangler whoami`, …) reports no login; `git config --show-origin --get-regexp 'credential|url\..*insteadof|http\..*extraheader'` prints nothing; `ssh-add -l` finds no agent. Run it as plain commands, one per line, or from a small script in your work folder, never one compound command, as for the Log line (`AGENTS.md`, "The record"). Log one line, pass or fail per item, never a value. Any failure means the session was started wrong: stop, log it, tell whoever started it. Never repair it yourself by sourcing or exporting settings.

