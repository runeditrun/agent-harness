# Business starter

The company computer's one scheduler. It reads the Business handover every 30 seconds without a model, runs the
company manager's set-up session until set-up is done, then wakes a guarded manager pass
(`skills/manage-on-schedule/run-pass.sh`) for the day, a Business wake, an owner's answer or request, a health or
access change, a verified release, and a publisher's `release-answer` line in the record's manager-jobs.md for a
release it holds. It reads each paired tool's door every minute and wakes the specialist for
an Uptime check down, an Oncall incident or recovery, or a new or regressed Spool issue.

Start it with `node starter/main.mjs <settings.json>`; `rer join` installs it as a user service. The settings name the
company folder, this harness, `node`, `rer`, the Business origin, the agent connections (`agent`: Claude or Codex,
each with its home and model, tried in order when one is out of quota; when all are, the starter says so once in a
`waiting` session with the time work starts again) and the `env` every child gets. On macOS,
`python3 -I starter/seal.py <settings.json>` starts it sealed: it sees only its company's folder, and of each agent
connection its sign-in alone. In a Claude home that is the managed policy files, this company's conversation folder and
the locks Claude holds to renew the sign-in. A Codex connection's `home` is `<company>/.seal/codex-<name>` and its
`auth` the host's `auth.json`, the one file of that Codex home the seal opens (Codex renews it there).

The company keeps one rer, in `sandbox/rer`, which no pass writes: a manager puts a newer version number in
`work/rer-update` and the starter installs it between passes (`rer_update.py`; a sealed starter restarts to do it).

Tests: `npm ci --prefix starter/fixtures --ignore-scripts && node --test starter/*.test.mjs`.
