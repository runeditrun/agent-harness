# Business starter

`rer join` installs this harness at the reviewed commit and starts `starter/main.mjs` in a user service. It uses the Business connection in the private company folder and Claude Code or Codex’s existing sign-in on that computer. It is the company computer’s one scheduler.

The starter reads the handover every 30 seconds. Until a setup session has finished, it starts the company manager (`roles/company-manager.md`) for setup. After that it wakes a manager pass for due `wake` entries, changes to grants and tool choices, new catalogue release pins, tool health transitions and a daily pass. Every pass runs through `skills/manage-on-schedule/run-pass.sh`: its lock, the scheduled authority and its command guard. Every ten minutes, when the company folder holds `release-watch.json`, it runs `release-watch.py`, which reads public tags and publisher runs with no credentials and no model and wakes the same locked pass only for a green release. It checks public tool addresses every five minutes. Wake progress survives service restarts in `starter-wakes.json` beside the starter settings; once it exists, setup is done. A company set up before the starter gets `{}` written there (0600) before its first start, so its first wake is a manager pass.

One service runs one process at a time, and setup takes the same pass lock. The starter itself reports only `started` and `working`; finished and stopped reports are the agent’s. Stop on the Business ends the running session, and stopping the service or revoking the computer ends it too.

The service runs while the computer’s user services are running. A powered-off or sleeping computer resumes work when it comes back. Linux can keep its user manager running after logout when lingering is enabled by the OS.
