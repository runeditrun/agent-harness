# Business starter

`rer join` installs this harness at the reviewed commit and starts `starter/main.mjs` in a user service. It uses the Business connection in the private company folder and Claude Code or Codex’s existing sign-in on that computer.

The starter reads the handover every 30 seconds. It wakes for due `wake` entries, changes to grants and tool choices, new catalogue release pins, tool health transitions, and a daily pass. It checks public tool addresses every five minutes and leaves release verification and incident work to the agent. Wake progress survives service restarts in the private Business state. One service runs one agent session at a time. Stop interrupts its session, and revoking the computer ends its connection.

The service runs while the computer’s user services are running. A powered-off or sleeping computer resumes work when it comes back. Linux can keep its user manager running after logout when lingering is enabled by the OS.
