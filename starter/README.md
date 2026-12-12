# Business starter

The company computer's one scheduler. It reads the Business handover every 30 seconds without a model, runs the
company manager's set-up session until set-up is done, then wakes a guarded manager pass
(`skills/manage-on-schedule/run-pass.sh`) right after setup and on the daily, Business, owner, health and access
wakes. The daily pass reads verified releases and holds
together. Set `releaseIntake` to `immediate` for a test company to also wake on verified releases and publisher
`release-answer` lines matching held releases. It reads each paired tool's door every minute and wakes the specialist for
an Uptime check down, an Oncall incident or recovery, or a new or regressed Spool issue.

Start it with `node starter/main.mjs <settings.json>`; `rer join` installs it as a user service. The settings name the
company folder, this harness, `node`, `rer`, the Business origin, the agent connections (`agent`: Claude or Codex,
each with its home and model). Setup and scheduled passes try Codex before Claude, in configured order within
each provider. They skip homes still at quota and move on only after a refusal before work. When all are at quota,
the starter says so once in a
`waiting` session with the time work starts again. The settings also name the `env` every child gets. On macOS,
`python3 -I starter/seal.py <settings.json>` starts it sealed: it sees only its company's folder, and of each agent
connection its sign-in alone. In a Claude home that is the managed policy files, this company's conversation folder and
the locks Claude holds to renew the sign-in. A Codex connection's `home` is `<company>/.seal/codex-<name>` and its
`auth` the host's `auth.json`, the one file of that Codex home the seal opens (Codex renews it there).

Managed companies keep one rer in `sandbox/rer`. Desktop companies select their launcher through
`.rer-home/data/rer/current` and retain the immutable version that runs the system service.
The harness checks the selected launcher against the settled npm version before tool release intake and requests that
version in `work/rer-update` if needed. Managed setup also waits for this check before the manager starts.
The manager and its grant child inherit the selected launcher on PATH.
The starter verifies the registry signature and installs the release between passes (`rer_update.py`). A sealed
starter restarts for the install. On desktop, the previous selection remains available and a failed activation
restores it. Queued releases and due daily intake wait for a verified installation while company
work continues.

Tests: `npm ci --prefix starter/fixtures --ignore-scripts && node --test starter/*.test.mjs`.
