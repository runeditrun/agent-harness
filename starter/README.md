# Business starter

The company computer's one scheduler. It reads the Business handover every 30 seconds without a model, runs the
company manager's set-up session until set-up is done, then wakes a guarded manager pass
(`skills/manage-on-schedule/run-pass.sh`) right after setup and on the daily, Business, owner, health and access
wakes. On upgrade it reconciles existing Business work from the handover and record without a new filing.
The manager assigns one step per actionable tool. The runner starts those specialists in parallel under the
same lock and Stop group. Event work shares the tool locks. The next poll hands changed results back to
the manager. Blocked, uncertain and completed steps do not spin. See
[parallel assignments](../skills/manage-on-schedule/SKILL.md#parallel-assignments).
A reconciliation alone never requests a launcher change or advances the daily checkpoint.
Private packs can exclude additional sources for every scheduled role by supplying
`skills/manage-on-schedule/excluded-sources.json` beside the guard. Its optional arrays of strings are
`hosts` (DNS names and their subdomains), `paths` (path components or sequences) and `literals`. The guard matches
literals whole, ignoring case, in command words, option values and path or address components. Numeric literals
refer to addressed records. To restrict only `read_relay`, use `relay_keys` for exact keys and `relay_paths` for path components
or sequences, including descendants. Each applies independently, ignoring case, to command options and
structured calls. Existing literals like `read_relay --key retired` also cover reordered and structured calls.
Shell history commands and personal session indexes are excluded even without a binding. Keep the file
private and free of secrets. This hook checks explicit inputs. It cannot isolate code.

The daily pass reads verified releases and holds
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
version in `work/rer-update` if needed. In daily mode, only due or deferred daily intake triggers this check.
Setup and ordinary wakes use the installed launcher. Managed setup waits for the check in immediate mode.
The manager and its grant child inherit the selected launcher on PATH.
The starter verifies the registry signature and installs the release between passes (`rer_update.py`). A sealed
starter restarts for the install. On desktop, the previous selection remains available and a failed activation
restores it. Queued releases and due daily intake wait for a verified installation while company
work continues.

Tests: `npm ci --prefix starter/fixtures --ignore-scripts && node --test starter/*.test.mjs`.
