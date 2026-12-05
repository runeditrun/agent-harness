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

A `release` signal starts `release-watch.py` as soon as the runner is free and the company has `release-watch.json`. The same watcher runs every ten minutes without a signal. It reads public tags and publisher runs without credentials or a model. It sends verified releases to the locked runner and leaves a busy or pending release for a later tick. A [timed manager hold](../skills/manage-on-schedule/SKILL.md#record-the-release-disposition) makes its exact tag eligible for delivery again at or after the clear time. Final manager dispositions end redelivery. When GitHub rate-limits the watcher, it logs the reset time and checks again at the next tick.

To watch paired tool events, put a private (0600) `tool-watch.json` in the company folder and restart its starter service. Its keys select `uptime` and `oncall`; each value names the `installation_id` from the Business, the installation's exact HTTPS `origin` with no trailing slash, and an ISO `after` timestamp for the start of watching. For example:

```json
{
  "uptime": { "installation_id": "uptime-installation-id", "origin": "https://uptime.example.com", "after": "2026-12-01T12:00:00Z" },
  "oncall": { "installation_id": "oncall-installation-id", "origin": "https://oncall.example.com", "after": "2026-12-01T12:00:00Z" }
}
```

Every minute the starter requests read-scoped access and reads the paired doors without a model. An open confirmed Uptime incident wakes the status editor. An active Oncall alert wakes the on-call responder. A read refusal leaves that source waiting for the next poll. The starter queues new native identifiers durably, retries when the shared pass lock is busy, and drops a queued wake after the specialist pass succeeds. It polls open records within the last 24 hours; the daily sweep covers older and already-closed records. The queue stores only seat, event type, identifiers and times.

After every poll the starter rewrites the private `starter-watch.json` beside its settings: its own `pid` and `started_at`, and for each watch the count of `polls`, the count of `fulfilled` reads with the time of the last (`fulfilled_at`), and the time and short `reason` of the last failure (where the read stopped and the Business or door refusal code, never a message or payload). A change between reading and waiting is also logged with its UTC time, the starter's PID and the reason. To show that the running watch read a door inside an interval, read the file at the start and the end: the same `pid` and `started_at` (the PID launchd reports for the service; `started_at` is a little after that PID's own start time and never before it, or the PID was reused), a higher `fulfilled` count, a `fulfilled_at` inside the interval and no `failed_at` inside it at or after that `fulfilled_at`. `reason` is kept after a later success, so compare `failed_at` with `fulfilled_at`.

Until setup has finished, the starter runs the company manager (`roles/company-manager.md`) for setup under the same lock. It checks public tool addresses every five minutes. Schedule progress survives service restarts in `starter-wakes.json`; once it exists, setup is done. A company set up before the starter gets `{}` written there (0600) before its first start.

The starter itself reports only `started` and `working` during setup. Stop ends the active worker and releases its pass lock. The service keeps reading the handover every 30 seconds while paused. Resume lets the same starter run eligible work again. Disconnect removes the service, and a starter that learns of server-side revocation through rer exits even while paused.

The service runs while the computer’s user services are running. A powered-off or sleeping computer resumes work when it comes back. Linux can keep its user manager running after logout when lingering is enabled by the OS.

## Private specialist work

The manager follows [Specialist dispatch](../skills/manage-on-schedule/SKILL.md#specialist-dispatch).
In protected starter settings, an object named `specialists` selects private routing. Start with an empty object
to retain genuine work while every door is held. The starter rereads this field on each active handover.
With a nonempty selection the existing Uptime and Oncall watches use their original specialist
dispatch unless their own matching private read seat is selected. A selected Lamp seat can independently
receive confirmed Uptime outages. With the empty hold-all selection the private queue retains all three.
The manager can record an independent tool-specific queue signal from its ordinary pass, including while a
door is denied. Manual queueing uses the company’s installed selection in `creds/rer-business/starter.json`.
It accepts a selected manual seat or the deliberate empty hold-all selection. An absent selection leaves private
manual intake closed. The native watch owns draft intake for HappyToHelp when automatic intake or native grant setup
is configured. Use the original UTC. Repeating it reuses its pending item or completed receipt. Leave watch
observations to their watch.

Keep admission settings private and update them under `passes/.lock`. For an incumbent `uptime` or `oncall`
read seat, set `origin` and `installationId` to the matching watch source. The scoped read supplies only the
matching observation count. Its cursor and receipts stay independent of any native note assignment.

### Business-issued Lamp and Spool

These adapters use installation-scoped Business issuance after the manager verifies the serving native
operation and the separate caller admission. Record `origin`, `issuer`, `installationId`, `version`, `sourceCommit`, `businessId`, `sponsorId`
and `executorId` from the verified pairing, the active mapped native sponsor and the paired executor.
Confirm the sponsor has native drafter or project rights and current consent. Set `platformSourceCommit` and
`platformVersionId` from the verified issuer's sole-serving Worker. The runner reads its
`/api/version` before obtaining access and again before the write. Set `policyRevision` to the confirmed
Business policy revision adopted by this installation. Verify its unscoped standard rule is autonomous
and live is blocked, including applicable overrides. The runner checks the observed decision on native
reads and readback. The receiver enforces sponsor access, policy, expiry and Pause on the actual write.
Preserve the company's imports-off and publication settings.

- For Lamp use `operation: "lamp.incidents.draft"`. Pin the watch's `uptimeOrigin` and
  `uptimeInstallationId`. Set `componentByMonitor` to the verified mapping from each authorized native
  monitor ID to its affected Lamp component ID. The watch supplies the original incident and UTC.
  A separate manager observation must match a unique live watch incident at that UTC. Only its canonical
  watch item owns the draft. The locked caller checks the still-open failure and native component, saves
  one unpublished draft, and reopens it through Lamp. Staff find it under **Incidents**.
- For Spool use `operation: "spool.issues.update"` and `project` from the sponsor's native project grant.
  The Business listing is `errors-workbench`. Issue writes also require `revisionFence`. Set its
  `sourceCommit` from SD's qualified state/revision-fenced release and its `versionId` from the
  immutable serving Spool Worker after the manager adopts that exact release. Confirm serving receiver
  coverage before imports-off issuance. An unfenced or unknown receiver stays held before `spool:issues`
  issuance, including the tested pre-fence 0.7.55 and 0.7.57 source commits. Remove `revisionFence` under
  the lock before putting back an unfenced receiver. The evidence watch has independent authority.
  Set `observeAfter` to the earliest approved native source UTC for an automatic watch. On idle handovers
  the starter holds the pass lock and uses only `spool:evidence` to discover open issues since that UTC.
  It queues original issue or regression times, including work that arrived while access was unavailable.
  The manager can also queue a dated observation through the existing intake. The locked caller finds the
  matching open issue, reads its evidence and revision, acknowledges it and reads the new revision.
  An ambiguous timestamp leaves the item pending. Staff can reopen the issue in the project's issue list.
- An independently admitted grouping proposal job retains its own operation and proposal grant.
  The in-tool job takes only a replay key and returns counts. Its provider receives the key for that specific
  job. The triage acknowledgement uses its own grant and leaves grouping alone.

The locked caller asks for exactly `lamp:read lamp:draft` or `spool:evidence spool:issues`.
It checks the deployed source, protected resource, paired Business issuer, scopes, sponsor and executor.
An uncertain native write keeps its exact arguments in its owner-only pending work file for same-key replay.
A verified readback replaces them with aggregate counts before the provider runs. Preserve pending files under
the same private custody on restart and put-back. Keep them out of transcripts, archives and reports. If
the replay window, release or principal changes after an attempted write, reconcile it with staff before
considering another assignment. Read cumulative saved outcomes with `node pack/starter/specialist-work.mjs totals lamp`
or `totals spool`. The receipt measures the saved operation. Verify delivery qualification against the serving
release and its independently observed delivery inventory.

### HappyToHelp installer grant

A protected `happyToHelpRelease` object selects the verified HTTPS `origin`, `installationId` and the
absolute deploy owner `stateFile`. The release observer's only additional selector is `observer.businessGrantId`, the existing
hosting grant for this installation. During the ordinary deploy child it seals a private digest of the
linked native workspace and sponsor with the baseline counts. The same manager pass seals the verified
take. A subsequently authorized installer work item supplies its own verified actor and native execution
counts. A missing before image, changed workspace or different work item leaves the interval unknown.
The receipt describes the completed write. The current composer contents require a separate native read.
Follow the scheduled skill’s disposition command after all the company's release checks. The runner
compares the Worker’s embedded upstream release and its deployment with the completed local deploy receipt.
Both installation revision and signed release commit enter the disposition. The release pass ends there.

For later grant setup, stage `nativeDraftSetup` and `specialists.happytohelp` under the pass lock.
Use the same verified `origin`, `issuer`, `installationId`, `accountId` (workspace), `principalId` (sponsor),
`version` and `sourceCommit` in both. Set the seat’s `draftWork.sourceCommit` to the same reviewed upstream commit.
Base assigns the installer client ID at issue time as `installer-grant:<grant ID>`.
In its `installer` object set `job` to `support-drafts`, `agentId` to the authorized installer agent ID,
and `businessGrantId` to the ordinary manager deploy grant. Set `rer` to the absolute qualified installer
launcher and `stateFile` to the existing deployer's absolute `.rer/deploy/<environment>.json` in the
control root. The deployer supplies its key reference during the roll. A later authorized setup or ordinary manager pass can verify and use it.

The runner resolves the owner record's `installerKey.keyFile` beside that record. It checks the manager's
paired Business and executor, live approved account grant, claimed origin and installation, deploy selector,
and the matching public key in the completed receipt. It leaves a pending upload or unavailable key held.
Keep production setup absent until SD qualifies the job and native readback on the claimed-upgrade path.

The `support-drafts` job requests one MCP scope, `happytohelp.drafts.prepare`, for 30 days. Before promotion,
native identity must confirm the issued grant, sponsor, installation, workspace, expiry, the sole delegation
scope `support.drafts.prepare` and its one draft-job target. The locked runner consumes the CLI's 0600 stage
by renaming the verified credential into `passes/native-draft-grant.json`. A token-free request record
remains under `passes/native-draft-installer/`. The pass log records the verified grant ID and issue UTC.

For an installer grant, the bearer identity must also return the issued agent ID and its assigned
`installer-grant:<grant ID>` client ID. The specialist keeps the first observed pending approval ID
in the original private work file. When it observes the first send, it keeps that decision ID too.
Repeated pending replies can carry a new decision ID for the same approval. On completion the same
bearer and wake key must return that approval's receipt, its original decision, the verified
agent and sponsor under `prepared_by`, and the sponsor in `approved_by`. Only the counts enter the
specialist pass. A missing approval observation or an unattributed autonomous or review result
leaves the original intent pending for reconciliation. Staff can independently match the approval
and decision to the assigned client and original key in the native owner audit.

For installer-managed intake, admit a HappyToHelp seat with the matching origin, issuer, installation,
workspace and sponsor and its independently qualified `draftWork` release. A new seat needs no `clientId`.
With installer setup selected, the locked watcher and specialist use Base’s assigned client ID from the
promoted credential. The request binds the original seat selection, including any existing configured
client ID. Changing that selection after issuance holds acquisition and renewal. A grant already in
another client’s custody stays in place. Seats using native consent retain their configured client pin.
The grant alone does not qualify a new Worker. Each pending key and attempted write stays bound to the
original client and grant. A replacement cannot take over that row.

An ordinary pass renews in the last tenth of the verified lifetime, up to three days before expiry.
Renewal requires fresh native proof of the active predecessor and the same sponsor, manager deploy grant,
installation, signer and job. Each successor has a separate attempt directory named for its predecessor.
The log links the two grant IDs. A missed renewal window, refused native read, identity mismatch or change
of custody holds for reconciliation. An expired bearer cannot prove whether another grant already superseded
it. A successful issue supersedes the prior bearer at Base, even if the caller loses the response.

A known pre-issuance refusal is reported and may retry. Preserve an uncertain request and any staged output.
The next entry can verify that exact output. A consumed stage cannot restore a withdrawn active credential.
Earlier installer stages and credentials without this version's attribution stay in their original custody.
For pack or Worker put-back, withdraw both `nativeDraftSetup` and the HappyToHelp seat under the pass lock
before selecting the predecessor. Keep the key, request directories, active file, release dispositions,
specialist receipts and pending keys in place. Resume only with matching authority and a qualified Worker.

### HappyToHelp draft intake and replay

After SD qualifies the serving Worker, its migration and its installer-issued grant, verify that
`sourceCommit` and `version` in the HappyToHelp seat match the serving release. Set the protected
`draftWork.sourceCommit` to the independently qualified source under `passes/.lock`. This pack admits
draft work only through the installer grant, on a release the manager took and whose take carries the
draft-work contract `happytohelp.installer-drafts/1`. The runner records that contract in
`passes/release-dispositions.json` from the
[publisher’s signed evidence](../skills/manage-on-schedule/SKILL.md#publisher-evidence), never from a
version or tag, and then moves an adopted seat to that release. A take without the evidence keeps the
seat where it was and holds draft work. Install this caller only after the authorized serving release
and grant are verified. The manager must be able to read Business Stop. Leave import off.

The manager takes the verified publisher notice through the ordinary release watcher. When it
chooses to deploy, the already-authorized hosting child can record a baseline for this take. The
locked specialist binds its first completion to that baseline. Independent database observation
at completion is unknown when the specialist has no completion reader. The authorized native
receipt still supplies the persisted-draft and delivery counts for the daily account.

On active, idle handovers the minute watch reads `happytohelp://draft-jobs/next` through the existing
native job grant for `support.drafts.prepare` on `projects/<workspace-id>/draft-jobs/next`. This works
with the Business ticket reader unavailable. Only an authorized null is empty. On a positive read the
starter saves the original requester UTC, a SHA-256 cursor, the exact opaque dispatch key and the grant
binding together under the lock. Repeated polls deduplicate by key even when several tickets have the
same source UTC. The watcher records completed reads in `starter-watch.json` after durable intake.

The locked runner rechecks the grant, release and Business Stop. HappyToHelp verifies current native
authority and policy, then saves an unsent draft or returns zero for the indicated generation. The runner
retains the original key across refusal, Pause, restart and an uncertain write. Each reconciled receipt
contributes once to `node pack/starter/specialist-work.mjs totals happytohelp`. Keep pending work from
another grant or outside the replay window for separately authorized reconciliation. Earlier generic
jobs keep their original keys and receipts. Unfinished generic writes wait while the native watch owns
intake. A saved generic receipt can finish its account.

For withdrawal or Worker put-back, take the pass lock, remove the entire HappyToHelp seat, and retain
the private queue, receipts, grant and forward schema. Stop both read and prepare before changing the
Worker. A pre-binding Worker can interpret a retained UUID as a generic request for its next ticket.
Keep the seat held across the pack or Worker return until the original authority and a compatible bound
job can reconcile the pending keys. Other seats retain their independent admissions.

### Native incident notes

The optional `incidentNote` admission is a separate writer. Its native client polls for an eligible open monitor
incident or active alert trigger and the source gets its own private queue entry. The incumbent Business watch
keeps its read scope and cursor. Only the locked specialist runner can add a note.

The adapter's consumer settings use the seat's `origin`, `issuer` and `installationId`. The nested
`incidentNote` object contains `version`, `sourceCommit`, `policyRevision`, `after` (source UTC), `targetId`
(one monitor or service), `clientId`, `principalId` (native sponsor), `credentialSha256` and `grantFile`
(absolute path in the native client's private store). The consumer reads an owner-only JSON record with
`origin`, `installationId`, `clientId`, `principalId`, `targets`, `scopes`, `access_token` and optional native
`expiresAt` in epoch milliseconds. The digest binds this reference to the high-entropy credential verified at
admission. Admit it only after the manager verifies installer issuance and reads back the grant in its native
client. Verify that the serving grant and store match the consumer before enabling it. Keep the file contents,
credential, record identifiers and note text out of prompts and logs.

- Oncall uses `incidents:read` and `incidents:write` for one service. The native service client derives an
  automation permission from incident writes. This adapter uses only three incident and alert reads and
  `oncall.notes.add`. The runner verifies the original unsuppressed trigger, unique linked active incident,
  service and revision. Staff see the attributed note in the incident timeline. Keep admission held pending
  a verified service-scoped installer grant.
- Uptime requires `uptime:read`, `uptime:operate` and responder authority on the selected monitor. The released
  0.5.57 and 0.5.58 integration credentials lack that authority. Keep the writer held until a qualified release
  provides the grant, an atomic check that the incident is still open, and attributable note readback.

An uncertain call retains its original arguments, key, grant binding and attempt time under the pass lock.
Oncall first checks its staff timeline for the exact resulting revision, note, client and sponsor. Reuse of
the retained call requires the same live observation, eligible incident, arguments and grant, within the
tool's replay window. Identity or revision drift holds the work for native reconciliation. To withdraw a note
seat, remove only `incidentNote` under the pass lock and preserve its private queue and receipts.

Private work shares the runner lock, Stop, provider cooldowns and the existing release watcher. After a denied
attempt, rechecks are eligible after one minute and run on active handover ticks. Retries rotate between tools.
If the computer is asleep, the provider is unavailable or a pass still holds the lock, the pending work waits.
The runner can reuse a saved receipt when reporting resumes. Keep `passes/specialist-work/` through upgrades
and put-back. To pause private assignments while keeping the watch collecting them, leave `specialists` present
as an empty object.

## Sealed start

On macOS a company whose agent must not see the rest of its computer runs the starter sealed: its user service runs
`/usr/bin/python3 -I <harness>/starter/seal.py <settings>` in place of `node <harness>/starter/main.mjs <settings>`.
`seal.py` checks the settings outside the seal, fills `seal.sb` for the company and replaces itself with `sandbox-exec`
running `main.mjs`. The starter, each setup session, pass and specialist, and everything they run inherit the seal:

- They read and write the company folder, and connect to the network on HTTPS (443), HTTP (80) and DNS (53) and to the
  company's own loopback ports (`"seal": {"ports": "<low>-<high>"}` in the settings; none when absent). Every other port,
  and this computer's own services by any of its addresses (an IPv4-mapped IPv6 address too), are closed. They listen only
  on those ports (a bind rule names a port, not an address, so on any interface): a server takes a port from that range,
  never port 0.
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
