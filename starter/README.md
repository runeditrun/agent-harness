# Business starter

`rer join` installs this harness at the reviewed commit and starts `starter/main.mjs` in a user service. It uses the Business connection in the private company folder and Claude Code or Codex’s existing sign-in on that computer. It is the company computer’s one scheduler.

The starter uses the paired computer’s credential to run `rer business call read_handover --json` every 30 seconds. On errors it doubles the delay up to five minutes, then returns to 30 seconds after a valid handover. The read uses no model.

After setup, each `new_work` or `owner_answer` signal starts a manager pass with that signal’s reason and timestamp. The starter queues signals in the private `starter-events.json` beside its settings and keeps the latest timestamp seen for each reason. Repeated handovers keep the same signal in the queue until a successful pass handles it. Each pass uses `skills/manage-on-schedule/run-pass.sh` with the scheduled authority, command guard and pass lock. Grant changes, tool choices, catalogue pins, health changes and the daily check can also wake a pass.

A `release` signal starts the existing `release-watch.py` as soon as the runner is free and the company has `release-watch.json`. The same watcher runs every ten minutes without a signal. It reads public tags and publisher runs without credentials or a model. It sends each verified release to the locked runner once, and leaves a busy or pending release for a later tick. When GitHub rate-limits the watcher, it logs the reset time and checks again at the next tick.

Until setup has finished, the starter runs the company manager (`roles/company-manager.md`) for setup under the same lock. It checks public tool addresses every five minutes. Schedule progress survives service restarts in `starter-wakes.json`; once it exists, setup is done. A company set up before the starter gets `{}` written there (0600) before its first start.

The starter itself reports only `started` and `working` during setup. Stop on the Business ends the running session and the starter exits. After Resume in the Business, start its local service again. Disconnect removes the service, and server-side revocation also ends the starter.

The service runs while the computer’s user services are running. A powered-off or sleeping computer resumes work when it comes back. Linux can keep its user manager running after logout when lingering is enabled by the OS.
