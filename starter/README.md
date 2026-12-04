# Business starter

`rer join` installs this harness at the reviewed commit and starts `starter/main.mjs` in a user service. It uses the Business connection in the private company folder and Claude Code or Codex’s existing sign-in on that computer. It is the company computer’s one scheduler.

The starter uses the paired computer’s credential to run `rer business call read_handover --json` every 30 seconds. On errors it doubles the delay up to five minutes, then returns to 30 seconds after a valid handover. The read uses no model.

After setup, each `new_work` or `owner_answer` signal starts a manager pass with that signal’s reason and timestamp. The starter queues signals in the private `starter-events.json` beside its settings and keeps the latest timestamp seen for each reason. Repeated handovers keep the same signal in the queue until a successful pass handles it. Each pass uses `skills/manage-on-schedule/run-pass.sh` with the scheduled authority, command guard and pass lock. Grant changes, tool choices, catalogue pins, health changes and the daily check can also wake a pass.

A `release` signal starts the existing `release-watch.py` as soon as the runner is free and the company has `release-watch.json`. The same watcher runs every ten minutes without a signal. It reads public tags and publisher runs without credentials or a model. It sends each verified release that no release hold covers to the locked runner once, and leaves a busy or pending release for a later tick. When GitHub rate-limits the watcher, it logs the reset time and checks again at the next tick.

A `new_work` signal also checks the Business specialist inbox, including the latest saved signal after a restart. The starter calls `specialist.events.pending` with a limit of one through the connected computer’s `rer business call`. The Business gives it a five-minute lease and a `retryAt` for the next check. A busy pass lock keeps the event waiting. Uptime events go to the status editor, Oncall alerts to the on-call responder, and other tools to their specialist. The pass receives the installation, source, event type, resource ID, event ID and time. It reads current records through the tool’s door.

A specialist uses the installation and event ID together to find any earlier acts before making a change. After handling, it leaves the verified acts in a private result file. The starter saves the exact `specialist.events.ack` request in a private file, passes it to `rer` by filename, and removes both files on confirmation. It can replay a request whose response was lost. If the computer restarts or the lease expires, the Business can redeliver the event. A completed local result supplies the same acts under the new lease. Owner decisions go through the company’s existing `session.report` flow.

The company needs a connected runner with standing Business access and tools paired with `app.pair`, verified by `app.verify_owner`, and configured to sign and emit their events. The pairing supplies the Business issuer, installation and trust settings. The runner uses its existing Business-wide MCP bearer. The daily management pass sweeps work that predates event delivery and queues on tools without signed event delivery.

Until setup has finished, the starter runs the company manager (`roles/company-manager.md`) for setup under the same lock. It checks public tool addresses every five minutes. Schedule progress survives service restarts in `starter-wakes.json`; once it exists, setup is done. A company set up before the starter gets `{}` written there (0600) before its first start.

The starter itself reports only `started` and `working` during setup. Stop ends the active worker and releases its pass lock. While paused, the service reads only the handover every 30 seconds. On Resume, the same starter can lease pending events. An interrupted specialist event becomes eligible again when its lease expires. Disconnect removes the service, and a starter that learns of server-side revocation through rer exits even while paused.

The service runs while the computer’s user services are running. A powered-off or sleeping computer resumes work when it comes back. Linux can keep its user manager running after logout when lingering is enabled by the OS.

## Testing the starter

From the harness root, run `pnpm install --frozen-lockfile` and `npm ci --prefix starter/fixtures --ignore-scripts`, then `pnpm typecheck` and `node --test starter/*.test.mjs`. The specialist and lifecycle tests run the pinned rer CLI against a loopback Business server.
