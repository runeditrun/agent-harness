# Business starter

`rer join` installs this harness at the reviewed commit and starts `starter/main.mjs` in a user service. It uses the Business connection in the private company folder and Claude Code or Codex’s existing sign-in on that computer. It is the company computer’s one scheduler.

In private starter settings, `agent` can be an ordered list of signed-in connections. Each entry gives the provider, absolute configuration home, and model. Set `bin` to the absolute executable path when it is outside the starter’s PATH.

```json
"agent": [
  { "kind": "claude", "home": "/srv/manager/claude", "model": "claude-opus-5-5" },
  { "kind": "codex", "home": "/srv/manager/codex", "model": "gpt-6.2-astra" }
]
```

Setup, manager passes and specialists try connections in order. A subscription refusal at startup moves the same brief to the next available connection under the pass lock. The starter records the provider’s reset in the private `passes/.agent-limits.json` and uses a 15-minute delay when the provider omits it. When every connection is full, the queued work waits for the first reset. Business, health and publisher checks continue. A refusal after work has started records the same reset and ends that attempt without replaying its work. Existing settings with one `agent` object continue to work.

The starter uses the paired computer’s credential to run `rer business call read_handover --json` every 30 seconds. On errors it doubles the delay up to five minutes, then returns to 30 seconds after a valid handover. The read uses no model.

After setup, each `new_work` or `owner_answer` signal starts a manager pass with that signal’s reason and timestamp. The starter queues signals in the private `starter-events.json` beside its settings and keeps the latest timestamp seen for each reason. Repeated handovers keep the same signal in the queue until a successful pass handles it. Each pass uses `skills/manage-on-schedule/run-pass.sh` with the scheduled authority, command guard and pass lock. Grant changes, tool choices, catalogue pins, health changes and the daily check can also wake a pass.

For `new_work`, the starter uses the Business handover’s `independent_new_work_at` cursor when present. A `null` cursor means there is no independent signal. The handover also includes `legacy_new_work_at` so a starter that was offline during an upgrade can pick up unread work from the old producer. Older handovers still use the retained `new_work` entry in `wake`, which may include a signal from an owner request. The starter tracks independent and legacy timestamps separately and keeps pending work across upgrades.

Each open owner request in `read_handover.requests` starts one pass by its id. The starter keeps the queued ids in `starter-events.json` across polls and restarts. A failed pass is retried while the request stays open. A request another computer is working on is left to it, and one the Business has closed is dropped from the queue. The pass receives the id on stdin and reads the owner’s words from the Business.

A `release` signal starts `release-watch.py` as soon as the runner is free and the company has `release-watch.json`. The same watcher runs every ten minutes without a signal. It reads public tags and the publisher's signed release notice without credentials or a model, verifies the notice with the company's own rer (the settings' `node` and `rer`, given to the watcher as `RER_STARTER_NODE` and `RER_STARTER_RER`) against the publisher anchors `pass-policy.json` names, and requires each GitHub run the notice names as its proof to have succeeded (a named run GitHub no longer keeps, a 404 after its retention window, does not hold: the signed notice is the proof). It sends verified releases to the locked runner and leaves a busy or pending release for a later tick. A [timed manager hold](../skills/manage-on-schedule/SKILL.md#record-the-release-disposition) makes its exact tag eligible for delivery again at or after the clear time. Final manager dispositions end redelivery. When GitHub rate-limits the watcher, it logs the reset time and checks again at the next tick.

The starter watches the company's tools that have an agent door it knows: Uptime, Oncall and Spool (listing `errors-workbench`). It finds them in `installations.list`, read every five minutes, so a tool added or paired later is watched without a file or a restart. Every minute, for each, it asks the Business for read access (`app.access` with the tool's read scope: `uptime:read`, `incidents:read`, `spool:evidence`), keeps the bearer for its life less a minute, and reads the door without a model:

- Uptime: an open confirmed incident on a failing check wakes the status editor (`check_down`).
- Oncall: an incident nobody has acknowledged (`incident_opened`), and an open incident whose source has recovered (`incident_source_recovered`), wake the on-call responder.
- Spool: an open issue (`issue_new`) or a regression (`issue_regressed`) wakes the triage engineer.

A refused read leaves that tool waiting for the next poll. A tool whose door is not paired (`seed_token_unavailable`), or a paired door that refuses the company's bearer (401: no company policy has reached it), wakes one manager pass to fix it, once per tool and state until it reads, and again once after the starter restarts. The starter queues new native identifiers durably and starts their specialist pass beside any manager pass, under its own lock (`passes/.specialist-lock`, one specialist pass at a time); it retries when that lock is busy and drops a queued wake after the specialist pass succeeds. It polls records from the last 24 hours; the daily sweep covers older and already-closed records. The queue stores only seat, tool, event type, identifiers and times.

After every poll the starter rewrites the private `starter-watch.json` beside its settings: its own `pid` and `started_at`, and for each watch the count of `polls`, the count of `fulfilled` reads with the time of the last (`fulfilled_at`), and the time and short `reason` of the last failure (where the read stopped and the Business or door refusal code, never a message or payload). A change between reading and waiting is also logged with its UTC time, the starter's PID and the reason. To show that the running watch read a door inside an interval, read the file at the start and the end: the same `pid` and `started_at` (the PID launchd reports for the service; `started_at` is a little after that PID's own start time and never before it, or the PID was reused), a higher `fulfilled` count, a `fulfilled_at` inside the interval and no `failed_at` inside it at or after that `fulfilled_at`. `reason` is kept after a later success, so compare `failed_at` with `fulfilled_at`.

Until setup has finished, the starter runs the company manager (`roles/company-manager.md`) for setup under the same lock. It checks public tool addresses every five minutes. Schedule progress survives service restarts in `starter-wakes.json`; once it exists, setup is done. A company set up before the starter gets `{}` written there (0600) before its first start.

The starter itself reports only `started` and `working` during setup. Stop ends the active worker and releases its pass lock. The service keeps reading the handover every 30 seconds while paused. Resume lets the same starter run eligible work again. Disconnect removes the service, and a starter that learns of server-side revocation through rer exits even while paused.

The service runs while the computer’s user services are running. A powered-off or sleeping computer resumes work when it comes back. Linux can keep its user manager running after logout when lingering is enabled by the OS.

## Sealed start

On macOS a company whose agent must not see the rest of its computer runs the starter sealed: its user service runs
`/usr/bin/python3 -I <harness>/starter/seal.py <settings>` in place of `node <harness>/starter/main.mjs <settings>`.
`seal.py` checks the settings outside the seal, fills `seal.sb` for the company and replaces itself with `sandbox-exec`
running `main.mjs`. The starter, each setup session, pass and specialist, and everything they run inherit the seal:

- They read and write the company folder, and connect to the network on HTTPS (443), HTTP (80) and DNS (53) and to the
  company's own loopback ports (`"seal": {"ports": "<low>-<high>"}` in the settings; none when absent). Every other port,
  and this computer's own services by any of its addresses (an IPv4-mapped IPv6 address too), are closed. They listen only
  on those ports (a bind rule names a port, not an address, so on any interface): a server takes a port from that range,
  never port 0. A company whose builds start a server on a port the kernel picks (Miniflare's build-time render, which a
  HappyToHelp build runs) sets `"seal": {"loopback": true}` as well: its processes then connect to this computer's own
  addresses on every port and listen on every port, and nothing else opens (every port but 443, 80 and 53 on any other
  address stays closed). That costs what the seal otherwise closes, so it is for a company that builds web apps and nothing
  else's: the company reaches every service this computer keeps on loopback, and a server of its own can take any port on
  any interface (the sandbox takes no port 0, no range and no single address, measured: `localhost` listens on every
  address). Without it, a render that listens on a port outside the company's own range stops with `listen EPERM`.
- They read the agent's program, Node, the login keychain (Claude's sign-in) and the managed policy files of the Claude
  home the settings name (`env.CLAUDE_CONFIG_DIR`), and write only this company's conversation folder there. That home's
  account file, settings, hooks, instructions, skills, plugins and other conversations stay closed, so a session starts with
  Claude's defaults but for the model: `seal.py` reads only the `model` those settings name and passes it on as
  `ANTHROPIC_MODEL` (a pass's own `--model` still wins).
- Every home folder, every other company, other Claude and Codex homes, other programs' temp folders (`/private/tmp`,
  `/private/var/tmp` and this user's `T`, `C` and `0` folders) and the sockets there (other companies' and the fleet's rer
  sockets among them), the user's preferences (cfprefsd's per-user agent), other processes and their arguments, other
  loopback ports and launchd stay closed. `pgrep` and `pkill` do not work inside (sysmond, which they ask, answers every
  process's arguments); a process is stopped by its PID. launchd refuses a sealed process every job request but one: it
  still lists this user's jobs with their program arguments and PIDs, which only a separate macOS user closes. The
  preference deny files no violation report: with one, a denied lookup now and then never returns and any program
  reading a preference (Node setting `process.title`) hangs.
- The settings, the `starter-service.json` beside them, the harness, `launch/`, `ENV.sh`, `handover.json`, the
  company's rer in `sandbox/rer` and the `pack` link cannot be changed or moved from inside, because programs outside
  the seal run or trust them. A file among them with a second name (a hard link made before the seal) makes the start
  refuse, and `seal.py` builds the company's `.seal/` scaffold without following a link a sealed process put there.
- No process inside reaches a container engine: the seal refuses every engine socket by its path (Docker Desktop's, its
  network helper's, any `docker.sock`, Colima, OrbStack, Lima, Rancher Desktop, Podman, containerd) and an engine's TCP
  ports (2375, 2376), because whoever talks to an engine can mount any folder of the computer. rer's isolated deploy
  needs one, so `seal.py` starts `engine-door.py` outside the seal, anchored to the starter's PID, on
  `engine-door.sock` in the short temp folder, and every child gets it as `DOCKER_HOST` (the docker CLI through
  `.seal/bin`). The door writes each request to the engine itself and forwards only rer's isolated build: the ping, a
  reduced `info`, `rer-deploy-<uuid>` volumes and containers whose whole creation body equals rer's registry or build
  stage (the pinned image, rer's scripts by SHA-256, no bind mounts, devices, capabilities or environment, read-only
  root, limits, a network only for the registry stage), attach, start, wait and removal of its own containers, and the
  pinned image's pull. Anything else is a 403 naming why, logged to the service's output. With no engine running it
  closes the connection, so rer reports that it needs a running Docker Engine. When the starter ends the door removes
  what it made. A rer whose isolated build sends another shape is refused until `PINNED` names it (today rer 0.2.209's
  scripts, which later rer keeps); rer's site build with a host tarball cache (a bind mount) is refused.
- The starter's environment is fixed: no variable of the service's parent passes in. Each child gets its settings'
  `env` plus the seal's own: `HOME` is the company's `.seal/home` (tools that keep files in `~` work and keep them in the
  company; its `Library/Keychains` links to this user's keychain folder, where Claude's sign-in is found), `TMPDIR` is a
  short temp folder (`/private/tmp/rer-seal-<uid>-<hash>`) that also holds rer's job, server and policy sockets and zsh's
  here-documents (`TMPPREFIX`), git, npm, AWS and Azure configuration that holds no login, and a PATH of the settings'
  folders the seal keeps open, with the agent's program through `.seal/bin`, so a program run by name never stops at a
  closed folder. The `mktemp` command there defaults generated names to that short temp folder. macOS `mktemp` handles
  explicit templates and `-p` as usual. rer 0.2.156 or newer makes its sockets there; older rer puts its policy socket
  in `/tmp`, which is closed.
- A setup session's brief, a pass's prompt and the starter's wake reasons go in on stdin, never in argv, which every
  process of this user outside a seal can read.

Requirements: the settings and the company folder are private (0600 and 0700), the company folder's name uses only
letters, digits and `-` (Claude names its conversation folder by the path with every other character as `-`), the
settings are inside the company folder, `harness` is the harness that holds this `seal.py`, each connection uses Claude,
and `env.HOME` is the home Claude signs in under. For a sealed pool, set the first entry’s absolute `bin`. Each connection uses that executable. The seal opens the existing external Claude home selected by `env.CLAUDE_CONFIG_DIR`, or the first entry’s home when that variable is absent. Additional homes must already exist inside the company folder. A refused start exits 2 and names the cause on stderr.

Working on a sealed company from outside its seal: the agent can write the company's `CLAUDE.md`, `.claude/`
(settings and hooks), `.mcp.json`, `.git/` (hooks and config) and its conversation folder's memory, and an unsealed
`claude` or `git` started in that folder runs what they say, outside the seal. Work on a sealed company only through its
seal. Outside it, start `claude` there only with `--safe-mode`, and read its files as data. Run no `git` in its folder:
`.git/config` can name programs git runs (`core.fsmonitor`, a pager, diff and filter drivers), which
`-c core.hooksPath=/dev/null` does not stop (measured: `core.fsmonitor` still ran). To read its history,
`git clone --no-local <company> <scratch folder>` and work in the clone, which copies no config or hooks.

### Managed local tool starts

The starter passes its settings path as `RER_HARNESS_SETTINGS` to sealed setup sessions and passes with a company
port allocation. From the company folder, use `python3 -I pack/starter/tool-start.py CHECKOUT setup`, `dev` or
`preview` with the tool's usual rer flags. The helper calls the configured launcher in that checkout with
`RER_LOCAL_PORTS=LOW-HIGH`, `--port LOW` and `TMPDIR` from `CLAUDE_CODE_TMPDIR`. Use `dev --stop` or `preview --stop`
through the same helper to use the same runtime paths. A stop passes the block in the environment.

The block holds seven ports plus one for each additional seed helper. Set `--helpers COUNT` before `CHECKOUT`
when first assigning a checkout with helper listeners. Later calls reuse the entire block. A request for more
ports than the saved block holds refuses with the existing assignment. The helper gives the owner-entry browser
its own private home and uses the company's `PLAYWRIGHT_BROWSERS_PATH` cache, defaulting to `.pw-browsers/`.

The installer supplies `seal.ports` from `CO_PORTS` and a company-local `env.RER_HOME`. It can add
`seal.reservedPorts`, an optional array of strings such as `["63250", "63253-63255"]`, for existing fixed listeners,
including ones that are currently stopped. All entries are inclusive and inside `seal.ports`. For new manual
listeners, `tool-start.py reserve LOW[-HIGH]` records the ports before starting them. The registry and tool homes
live in the company's `.rer-tools/`. Each tool home has its own servers, jobs and door directories. Package
downloads use the company home’s npm cache. Preserve the registry on refresh and keep the existing blocks when
updating reservations. Stopping a tool leaves its block assigned to its company-relative checkout path.

## Testing the starter

From the harness root, run `npm ci --prefix starter/fixtures --ignore-scripts` and `node --test starter/*.test.mjs`. The Stop, Resume and Disconnect fixture runs the pinned rer CLI against a loopback Business server.
