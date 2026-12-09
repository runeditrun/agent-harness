# Business starter

`rer join` installs this harness at the reviewed commit and starts `starter/main.mjs` in a user service. It uses the Business connection in the private company folder and Claude Code or Codex’s existing sign-in on that computer. It is the company computer’s one scheduler.

The starter uses the paired computer’s credential to run `rer business call read_handover --json` every 30 seconds. On errors it doubles the delay up to five minutes, then returns to 30 seconds after a valid handover. The read uses no model.

After setup, each `new_work` or `owner_answer` signal starts a manager pass with that signal’s reason and timestamp. The starter queues signals in the private `starter-events.json` beside its settings and keeps the latest timestamp seen for each reason. Repeated handovers keep the same signal in the queue until a successful pass handles it. Each pass uses `skills/manage-on-schedule/run-pass.sh` with the scheduled authority, command guard and pass lock. Grant changes, tool choices, catalogue pins, health changes and the daily check can also wake a pass.

A `release` signal starts the existing `release-watch.py` as soon as the runner is free and the company has `release-watch.json`. The same watcher runs every ten minutes without a signal. It reads public tags and the publisher's signed release notice without credentials or a model, verifies the notice with the company's own rer (the settings' `node` and `rer`, given to the watcher as `RER_STARTER_NODE` and `RER_STARTER_RER`) against the publisher anchors `pass-policy.json` names, and requires each GitHub run the notice names as its proof to have succeeded (a named run GitHub no longer keeps, a 404 after its retention window, does not hold: the signed notice is the proof). It sends each verified release to the locked runner once, and leaves a busy or pending release for a later tick. When GitHub rate-limits the watcher, it logs the reset time and checks again at the next tick.

The starter watches the company's tools that have an agent door it knows: Uptime, Oncall and Spool (listing `errors-workbench`). It finds them in `installations.list`, read every five minutes, so a tool added or paired later is watched without a file or a restart. Every minute, for each, it asks the Business for read access (`app.access` with the tool's read scope: `uptime:read`, `incidents:read`, `spool:evidence`), keeps the bearer for its life less a minute, and reads the door without a model:

- Uptime: an open confirmed incident on a failing check wakes the status editor (`check_down`).
- Oncall: an incident nobody has acknowledged (`incident_opened`), and an open incident whose source has recovered (`incident_source_recovered`), wake the on-call responder.
- Spool: an open issue (`issue_new`) or a regression (`issue_regressed`) wakes the triage engineer.

A refused read leaves that tool waiting for the next poll. A tool whose door is not paired (`seed_token_unavailable`), or a paired door that refuses the company's bearer (401: no company policy has reached it), wakes one manager pass to fix it, once per tool and state until it reads, and again once after the starter restarts. The starter queues new native identifiers durably, retries when the shared pass lock is busy, and drops a queued wake after the specialist pass succeeds. It polls records from the last 24 hours; the daily sweep covers older and already-closed records. The queue stores only seat, tool, event type, identifiers and times.

Until setup has finished, the starter runs the company manager (`roles/company-manager.md`) for setup under the same lock. It checks public tool addresses every five minutes. Schedule progress survives service restarts in `starter-wakes.json`; once it exists, setup is done. A company set up before the starter gets `{}` written there (0600) before its first start.

The starter itself reports only `started` and `working` during setup. Stop ends the active worker and releases its pass lock. The service keeps reading the handover every 30 seconds while paused. Resume lets the same starter run eligible work again. Disconnect removes the service, and a starter that learns of server-side revocation through rer exits even while paused.

The service runs while the computer’s user services are running. A powered-off or sleeping computer resumes work when it comes back. Linux can keep its user manager running after logout when lingering is enabled by the OS.

## Sealed start

On macOS a company whose agent must not see the rest of its computer runs the starter sealed: its user service runs
`/usr/bin/python3 -I <harness>/starter/seal.py <settings>` in place of `node <harness>/starter/main.mjs <settings>`.
`seal.py` checks the settings outside the seal, fills `seal.sb` for the company and replaces itself with `sandbox-exec`
running `main.mjs`. The starter, each setup session, pass and specialist, and everything they run inherit the seal:

- They read and write the company folder, and connect to the network and to the company's own loopback ports
  (`"seal": {"ports": "<low>-<high>"}` in the settings; none when absent). A company whose builds start a server on a
  port the kernel picks (Miniflare's build-time render, which a HappyToHelp build runs) sets `"seal": {"loopback": true}`
  as well: its processes then connect to this computer's own addresses on every port. That costs what the seal otherwise
  closes: the company reaches every service this computer keeps on loopback. Without it, that render stops with
  `connect EPERM 127.0.0.1:<port>`.
- They read the agent's program, Node, the login keychain (Claude's sign-in) and the managed policy files of the Claude
  home the settings name (`env.CLAUDE_CONFIG_DIR`), and write only this company's conversation folder there. That home's
  account file, settings, hooks, instructions, skills, plugins and other conversations stay closed, so a session starts with
  Claude's defaults but for the model: `seal.py` reads only the `model` those settings name and passes it on as
  `ANTHROPIC_MODEL` (a pass's own `--model` still wins).
- Every home folder, every other company, other Claude and Codex homes, other programs' temp folders, other processes,
  other loopback ports and launchd stay closed.
- The settings, the `starter-service.json` beside them, the harness, `launch/`, `ENV.sh`, `handover.json`, the
  company's rer in `sandbox/rer` and the `pack` link cannot be changed or moved from inside, because programs outside
  the seal run or trust them.
- The starter's environment is fixed: no variable of the service's parent passes in. Each child gets its settings'
  `env` plus the seal's own: a temp folder in the company (`.seal/`), a short one for sockets, git, npm, AWS and Azure
  configuration that holds no login, and a PATH of the settings' folders the seal keeps open, with the agent's program
  through `.seal/bin`, so a program run by name never stops at a closed folder.

Requirements: the settings and the company folder are private (0600 and 0700), the settings are inside the company
folder, `harness` is the harness that holds this `seal.py`, `agent.kind` is `claude`, and `env.HOME` is the home Claude
signs in under. A refused start exits 2 and names the cause on stderr.

## Testing the starter

From the harness root, run `npm ci --prefix starter/fixtures --ignore-scripts` and `node --test starter/*.test.mjs`. The Stop, Resume and Disconnect fixture runs the pinned rer CLI against a loopback Business server.
