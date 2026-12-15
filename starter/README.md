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

A named manager job can run alone in a pass of its own on one of the Claude connections the settings already save. The
operator lists them with `RER_STARTER_SETTINGS=<settings.json> python3 -I skills/manage-on-schedule/manager-job.py choices`
and files the job once with `... manager-job.py file <company> <id> <home> <full model ID> [<listing>] < text`, which
records that exact connection and the text in `passes/jobs/<id>/filing.json`, never in the shared manager-jobs.md, so no
ordinary pass takes it up. Nothing is added to the settings, and a filing grants nothing: the job runs only while the
settings' `agent` list, as generated now, saves the filed home exactly once as Claude with the filed model, so settings
regenerated with that same connection keep it armed. A filing never replaces another and is never rebound: while that
connection is removed, repeated or changed, or the settings cannot be read, the job is `unbound`, starts nothing and
holds nothing back; it runs once the same connection is saved again. The starter starts
it once, when nothing else runs, and starts nothing beside it. Its runner takes the pass lock and the specialist lock
together, so no specialist runs beside it either; either held leaves the job armed for later. Stop, a shutdown, a
restart or a lost runner holds it, also once taken but not yet started; it is never retried. Its runner records both
locks' identities before taking them, so a lock a lost runner leaves is released once that runner and its process group
are gone, and other work resumes; a lock of any other identity is never touched. It runs through `agent_pool.py --only` on that connection alone, and its terminal keeps the attempt's own
usage finding, read after the run. Its receipts are in `passes/jobs/<id>/` (`skills/manage-on-schedule/manager_job.py`).
Afterwards the starter compares the job's own rows, its `listing`'s (every choice for a job that names none), with the
Business's choices at dispatch. A change there, an append of the `listing` included, is held in `hold.json`, since
nothing the starter receives shows which session made it: while those rows are exactly as the job left them they read as
they were before it, so they wake nothing and are never saved as seen. Every other change, made before, during or after
the job, wakes as usual, also when it comes in the same read. The first read in which the job's rows differ ends that
hold for good (`hold-ended.json`), so the same rows returning later, across a restart too, wake like any change. A job
whose connection is at its limit is not due until the limit resets, so other work goes on meanwhile; while
`manager-job.py status` cannot answer, no job starts, a terminal one is still settled from its receipts, and the starter
waits on a started or locked one instead of running anything beside it.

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
