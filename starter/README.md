# Business starter

`rer join` installs this harness at the reviewed commit and starts `starter/main.mjs` in a user service. It uses the Business connection in the private company folder and Claude Code or Codex’s existing sign-in on that computer. It is the company computer’s one scheduler.

The starter uses the paired computer’s credential to run `rer business call read_handover --json` every 30 seconds. On errors it doubles the delay up to five minutes, then returns to 30 seconds after a valid handover. The read uses no model.

After setup, each `new_work` or `owner_answer` signal starts a manager pass with that signal’s reason and timestamp. The starter queues signals in the private `starter-events.json` beside its settings and keeps the latest timestamp seen for each reason. Repeated handovers keep the same signal in the queue until a successful pass handles it. Each pass uses `skills/manage-on-schedule/run-pass.sh` with the scheduled authority, command guard and pass lock. Grant changes, tool choices, catalogue pins, health changes and the daily check can also wake a pass.

A `release` signal starts the existing `release-watch.py` as soon as the runner is free and the company has `release-watch.json`. The same watcher runs every ten minutes without a signal. It reads public tags and publisher runs without credentials or a model. It sends each verified release to the locked runner once, and leaves a busy or pending release for a later tick. When GitHub rate-limits the watcher, it logs the reset time and checks again at the next tick.

To watch paired tool events, put a private (0600) `tool-watch.json` in the company folder and restart its starter service. Its keys select `uptime` and `oncall`; each value names the `installation_id` from the Business, the installation's exact HTTPS `origin` with no trailing slash, and an ISO `after` timestamp for the start of watching. For example:

```json
{
  "uptime": { "installation_id": "uptime-installation-id", "origin": "https://uptime.example.com", "after": "2026-12-01T12:00:00Z" },
  "oncall": { "installation_id": "oncall-installation-id", "origin": "https://oncall.example.com", "after": "2026-12-01T12:00:00Z" }
}
```

Every minute the starter requests read-scoped access (`app.access`) and reads the paired doors without a model. When the Business returns the bearer (Train 43), the starter reads the door with it. When it returns `broker_required` metadata (Train 44 onward), the starter reads through this computer's isolated app broker with `rer business app mcp --app SEED --installation-id ID --scope SCOPE`, so the app bearer and the broker's proof stay in the broker and never reach the starter. That needs an rer with `business app mcp`, the broker socket in the settings' `env` as `RER_APP_BROKER_SOCKET` (an absolute path), the broker provisioned for this computer in the Business, and the owner's current approval of this computer, installation and scope. An open confirmed Uptime incident wakes the status editor. An active Oncall alert wakes the on-call responder. A read refusal leaves that source waiting for the next poll. The starter queues new native identifiers durably, retries when the shared pass lock is busy, and drops a queued wake after the specialist pass succeeds. It polls open records within the last 24 hours; the daily sweep covers older and already-closed records. The queue stores only seat, event type, identifiers and times.

After every poll the starter rewrites the private `starter-watch.json` beside its settings: its own `pid` and `started_at`, and for each watch the count of `polls`, the count of `fulfilled` reads with the time of the last (`fulfilled_at`), and the time and short `reason` of the last failure (where the read stopped and the Business, broker or door refusal code, never a message or payload; for example `access:app_consent_required`, `broker:unavailable`, `broker:http-403` or `oncall.alerts.list:http-401`). A change between reading and waiting is also logged with its UTC time, the starter's PID and the reason. To show that the running watch read a door inside an interval, read the file at the start and the end: the same `pid` and `started_at` (the PID launchd reports for the service), a higher `fulfilled` count and a `fulfilled_at` inside the interval.

Until setup has finished, the starter runs the company manager (`roles/company-manager.md`) for setup under the same lock. It checks public tool addresses every five minutes. Schedule progress survives service restarts in `starter-wakes.json`; once it exists, setup is done. A company set up before the starter gets `{}` written there (0600) before its first start.

The starter itself reports only `started` and `working` during setup. Stop ends the active worker and releases its pass lock. The service keeps reading the handover every 30 seconds while paused. Resume lets the same starter run eligible work again. Disconnect removes the service, and a starter that learns of server-side revocation through rer exits even while paused.

The service runs while the computer’s user services are running. A powered-off or sleeping computer resumes work when it comes back. Linux can keep its user manager running after logout when lingering is enabled by the OS.

## Sealed start

On macOS a company whose agent must not see the rest of its computer runs the starter sealed: its user service runs
`/usr/bin/python3 -I <harness>/starter/seal.py <settings>` in place of `node <harness>/starter/main.mjs <settings>`.
`seal.py` checks the settings outside the seal, fills `seal.sb` for the company and replaces itself with `sandbox-exec`
running `main.mjs`. The starter, each setup session, pass and specialist, and everything they run inherit the seal:

- They read and write the company folder, and connect to the network and to the company's own loopback ports
  (`"seal": {"ports": "<low>-<high>"}` in the settings; none when absent). They listen only on those ports (a bind rule
  names a port, not an address, so on any interface): a server takes a port from that range, never port 0.
- They read the agent's program, Node, the login keychain (Claude's sign-in) and the managed policy files of the Claude
  home the settings name (`env.CLAUDE_CONFIG_DIR`), and write only this company's conversation folder there. That home's
  account file, settings, hooks, instructions, skills, plugins and other conversations stay closed, so a session starts with
  Claude's defaults but for the model: `seal.py` reads only the `model` those settings name and passes it on as
  `ANTHROPIC_MODEL` (a pass's own `--model` still wins).
- Every home folder, every other company, other Claude and Codex homes, other programs' temp folders (`/private/tmp`,
  `/private/var/tmp` and this user's `T`, `C` and `0` folders), the user's preferences (cfprefsd's per-user agent), other
  processes, other loopback ports and launchd stay closed.
- The settings, the `starter-service.json` beside them, the harness, `launch/`, `ENV.sh`, `handover.json`, the
  company's rer in `sandbox/rer` and the `pack` link cannot be changed or moved from inside, because programs outside
  the seal run or trust them. A file among them with a second name (a hard link made before the seal) makes the start
  refuse, and `seal.py` builds the company's `.seal/` scaffold without following a link a sealed process put there.
- The starter's environment is fixed: no variable of the service's parent passes in. Each child gets its settings'
  `env` plus the seal's own: a temp folder in the company (`.seal/`), a short one for sockets and zsh's here-documents
  (`TMPPREFIX`), git, npm, AWS and Azure
  configuration that holds no login, and a PATH of the settings' folders the seal keeps open, with the agent's program
  through `.seal/bin`, so a program run by name never stops at a closed folder.

Requirements: the settings and the company folder are private (0600 and 0700), the company folder's name uses only
letters, digits and `-` (Claude names its conversation folder by the path with every other character as `-`), the
settings are inside the company folder, `harness` is the harness that holds this `seal.py`, `agent.kind` is `claude`,
and `env.HOME` is the home Claude signs in under. A refused start exits 2 and names the cause on stderr.

## Testing the starter

From the harness root, run `npm ci --prefix starter/fixtures --ignore-scripts` and `node --test starter/*.test.mjs`. The Stop, Resume and Disconnect fixture runs the pinned rer CLI against a loopback Business server.
