---
name: release
description: Take verified tool releases and launcher updates.
---

# Releases

Take a tool's new release when it suits the business. `python3 -I pack/skills/manage-on-schedule/release-watch.py .
--daily-intake` lists the verified releases of the tools the company watches, and `release-watch.py . --verify-release
OWNER/NAME TAG` checks any release yourself (its signed notice and proof runs).

Before you deploy, write a restore point in the tool's page: the Worker version now serving, a D1 Time Travel bookmark
(`wrangler d1 time-travel info <database> --json` under the grant), and the undo, `rer deploy --put-back <version>`. If
a release asks for writers to pause, pause them briefly inside the deploy: check that nothing is in flight, set the
Worker's cron schedules to `[]`, deploy in place, then put the schedules back exactly as you read them, on failure too.
Check the tool from outside afterwards.

End each tool with `release-watch.py . --finish-release TOOL TAG COMMIT`. Hold a release only when it fails to install
or run: `--hold-release TOOL TAG COMMIT <UTC recheck>`, naming the failure.

**rer.** Use the `rer` on PATH. For a fix to this company's own rer fault, put the fixed version in `work/rer-update`
and end the session. The starter installs it between sessions.
