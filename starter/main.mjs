import { execFile } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { existsSync } from 'node:fs';
import { lstat, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { basename, dirname, join, resolve } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { promisify } from 'node:util';
import { call, linkPack, runJob, runPass, runSpecialists, startSetup, takeLock, updateRer, watchReleases } from './processes.mjs';
import { companyWork, toolBooks } from './company-work.mjs';
import { applyHold, endJob, heldCursors, jobStatus, reconcileJobs, settleJob } from './jobs.mjs';
import { watchTools } from './health.mjs';
import { keepSealTemp } from './seal-temp.mjs';
import { catalogueRelease, nextWork, queueReleaseAnswers, queueRequests, queueRerVersion, queueWakes, releaseWakes } from './wakes.mjs';
import { pollToolEvents, queueToolEvents, toolPollMs, toolSources } from './tool-events.mjs';

const pollMs = 30_000, healthMs = 5 * 60_000, releaseMs = 10 * 60_000, retryMs = 5 * 60_000;
const terminal = new Set(['finished', 'stopped', 'waiting']);
const busy = 75, exhausted = 76, restart = 77, launcherDeferred = 78;
const handoverWakes = new Set(['owner_answer', 'new_work']);
// A wait longer than an unknown reset's quarter hour (agent_limits.py) is one the owner is told about.
const tellLimitMs = 20 * 60_000;

async function poolReadyAt(config) {
 const limits = await read(join(config.folder, 'passes', '.agent-limits.json'));
 if (!limits) return 0;
 const agents = Array.isArray(config.agent) ? config.agent : [config.agent];
 return Math.min(...agents.map(({ kind, home }) => {
  const account = home ?? config.env[kind === 'claude' ? 'CLAUDE_CONFIG_DIR' : 'CODEX_HOME'] ?? '';
  return (limits[kind + ':' + account] ?? 0) * 1000;
 }));
}

async function save(path, value) {
 const staged = path + '.' + randomUUID();
 try {
  await writeFile(staged, JSON.stringify(value) + '\n', { flag: 'wx', mode: 0o600 });
  await rename(staged, path);
 } finally { await rm(staged, { force: true }); }
}
async function readText(path) {
 try { return await readFile(path, 'utf8'); }
 catch (error) { if (error.code === 'ENOENT') return null; throw error; }
}
async function read(path) {
 const text = await readText(path);
 if (text === null) return null;
 try { return JSON.parse(text); } catch { throw Object.assign(Error('A starter file is not JSON.'), { path, code: 'not JSON' }); }
}
// Why a check failed, with no secret: the Business call and its refusal code or exit, the file and its error code, or the
// error's kind and the starter line it came from. Never an error's message, which can carry a reply or a path's contents.
function failure(error) {
 if (!(error instanceof Object)) return typeof error;
 if (error.tool) return `Business call ${error.tool}: ${error.code ?? error.exit}`;
 if (error.path) return `${basename(error.path)}: ${error.code ?? error.name}`;
 const at = /\/([\w.-]+\.mjs):(\d+)/.exec(error.stack ?? '');
 return `${typeof error.code === 'string' ? error.code : error.name ?? 'unknown'}${at ? ` at ${at[1]}:${at[2]}` : ''}`;
}

// The starter reports only started and working: a finished or stopped report can mail the owner, and those are the agent's.
async function run(file) {
 const info = await lstat(file);
 if (!info.isFile() || info.uid !== process.getuid() || (info.mode & 0o077)) throw Error('Starter settings must be a private file owned by this user.');
 const config = await read(file), snapshot = join(dirname(file), 'starter-wakes.json');
 config.settingsFile = resolve(file);
 // Keep the desktop service settings pinned while scheduled calls and the PATH launcher both follow the current package.
 if (config.desktop === true) {
  const { stdout } = await promisify(execFile)('python3',
   ['-I', '-B', join(config.harness, 'starter', 'rer_update.py'), config.settingsFile, '--desktop-launcher'],
   { cwd: config.folder, env: config.env, timeout: 10_000 });
  config.rer = stdout.trim();
 }
 // A joined computer can instead supply its own launcher, which the company installer cannot replace.
 const companyLauncher = config.rer === join(config.folder, 'sandbox/rer/node_modules/@runeditrun/rer/global/rer.mjs');
 const immediateReleases = config.releaseIntake === 'immediate';
 const eventFile = join(dirname(file), 'starter-events.json');
 // The watch receipt: this process's own count of fulfilled polls per watch, so a timed preflight can attribute one to it.
 const watchFile = join(dirname(file), 'starter-watch.json');
 const receipt = { pid: process.pid, started_at: new Date().toISOString(), watches: {} };
 const available = new Map(), access = new Map();
 let apps, nextApps = 0, nextToolPoll = 0;
 await linkPack(config);
 let previous = await read(snapshot), events = await read(eventFile) ?? { seen: {}, pending: [] };
 // The fleet test computer can retry a closed door after a restart. Daily installs must not wake a manager for an unchanged door.
 if (immediateReleases && previous?.closedDoors) previous = { ...previous, closedDoors: [] };
 // worker holds passes/.lock (setup, manager pass, release); beside is a specialist wake under its own lock, so a tool's
 // event starts while a routine manager pass runs instead of queuing behind it.
 let worker, beside, health = previous?.health ?? {}, nextHealth = 0, nextRelease = 0, retryAt = 0, pollDelay = pollMs, toldLimit = 0;
 let launcherRetryAt = 0, jobRetryAt = 0;
 const stop = new AbortController();
 const finish = () => stop.abort();
 process.on('SIGINT', finish);
 process.on('SIGTERM', finish);
 const business = (tool, args, signal = stop.signal) => call(config, tool, args, signal);
 const report = (session, state, words) => business('session.report', ['--session', session, '--state', state, '--words', words]);
 const saveProgress = async next => { await save(snapshot, next); previous = next; };
 const saveEvents = async next => { await save(eventFile, next); events = next; };
 // A pass acknowledges its own wake and every handover wake it was also named (one pass reads one current handover). A
 // finished setup covers the handover wakes the Business stamped before it started: the connection it was started for.
 const finishPass = async ({ kind, next, event, also = [], toolEvents, startedAt, record }, paused = false) => {
  if (next) {
   if (kind === 'pass' && next.company) next.company.revision = (await toolBooks(record)).revision;
   const progress = kind === 'setup' ? { ...next, firstManagementPending: true } : next;
   await saveProgress(paused ? { ...progress, paused: true } : progress);
  }
  const handled = new Set(toolEvents ?? [event, ...also].filter(Boolean));
  const covered = row => kind === 'setup' && handoverWakes.has(row.reason) && Date.parse(row.at) <= startedAt;
  const pending = events.pending.filter(row => !handled.has(row) && !covered(row));
  if (pending.length !== events.pending.length) await saveEvents({ ...events, pending });
 };
 // Keep the pass's input paired with the runbooks it left behind. No wake, result
 // or daily work is acknowledged until a pass actually succeeds.
 const rememberInterruption = async ({ kind, next, record, code }) => {
  if (kind !== 'pass' || !previous?.company || code === busy || code === exhausted) return;
  const { books, result } = next.company;
  const { revision } = await toolBooks(record);
  if (revision === next.company.revision && result === previous.company.result) return;
  await saveProgress({ ...previous, interrupted: { books, revision, result } });
 };
 const stopWorker = async (paused = false) => {
  // Capture success before cancellation. A worker can handle TERM and exit zero.
  const running = [beside, worker].filter(Boolean).map(active => ({ active,
   finished: active.done && active.code === 0 && (active.event || active.toolEvents || active.kind === 'pass') }));
  for (const { active } of running) active.stop();
  // Both end within one grace period; their wakes are saved one at a time (each rewrites starter-events.json).
  for (const { active, finished } of running) {
   await active.completed;
   // Stop or shutdown ended a filed job's pass: its one outcome is held, with no report, mail or retry.
   if (active.kind === 'job') await endJob(config, active.job, paused ? 'stopped' : 'interrupted').catch(() => console.error('The Business starter could not hold its filed job.'));
   if (finished) {
    try { await finishPass(active, paused); }
    catch { console.error('The Business starter could not save its completed wake.'); return; }
   } else await rememberInterruption(active);
   if (active === beside) beside = undefined; else worker = undefined;
  }
 };
 const begin = (kind, work, fields = {}) => {
  const active = { ...work, ...fields, kind, startedAt: Date.now(), done: false, code: -1 };
  work.completed.then(code => { active.code = code; active.done = true; });
  return active;
 };
 const settle = async active => {
  const { kind, code, event } = active;
  // A filed job records its own outcome. One that did not start (busy, waiting or refused) is looked at again later.
  if (kind === 'job') { jobRetryAt = Date.now() + retryMs; return; }
  if (code === 0) await finishPass(active);
  else if (code === launcherDeferred && kind === 'release') nextRelease = 0;
  else if (code === exhausted && kind === 'release') nextRelease = Math.min(nextRelease, await poolReadyAt(config));
  else if (code !== exhausted && code !== busy && (kind === 'pass' || kind === 'specialist' || event)) {
   await rememberInterruption(active);
   retryAt = Date.now() + retryMs;
  }
 };
 const noteRer = async () => {
  const manifest = await read(join(dirname(config.rer), '..', 'package.json'));
  const noted = queueRerVersion(manifest?.version, events);
  if (noted !== events) await saveEvents(noted);
 };
 const launcherReady = async () => {
  if (Date.now() < launcherRetryAt) return false;
  const check = updateRer(config, '--request-latest');
  const cancel = () => check.stop();
  stop.signal.addEventListener('abort', cancel, { once: true });
  try {
   if (await check.completed === 0) return true;
   launcherRetryAt = Date.now() + retryMs;
   return false;
  } finally { stop.signal.removeEventListener('abort', cancel); }
 };
 try {
  if (immediateReleases) await noteRer();
  for (let wait = 0; !stop.signal.aborted; wait = pollDelay) {
   await delay(wait, undefined, { signal: stop.signal }).catch(error => { if (!stop.signal.aborted) throw error; });
   if (stop.signal.aborted) break;
   // Every turn first has its temp folder: a clean-up outside the seal may have removed it while the starter waited.
   if (!await keepSealTemp()) {
    console.error(`${new Date().toISOString()} The Business starter (${process.pid}) cannot make its seal's temp folder again here; it restarts through seal.py.`);
    process.exitCode = restart;
    return;
   }
   let readHandover = false;
   try {
    const handover = await business('read_handover');
    if (typeof handover?.stopped !== 'boolean') throw Error('Business returned an invalid handover.');
    if (stop.signal.aborted) break;
    readHandover = true;
    pollDelay = pollMs;
    if (handover.stopped) {
     await stopWorker(true);
     // Stop reaches a filed job's runner this starter did not start (a former starter's orphan) too.
     if ((await jobStatus(config))?.some(job => job.state === 'dispatched' || job.stranded)) await reconcileJobs(config, true);
     if (previous && !previous.paused) {
      await saveProgress({ ...previous, paused: true }).catch(() => {
       console.error('The Business starter could not save its pause state.');
      });
     }
     continue;
    }
    // A publisher's answer to a held release reaches the manager through the record it reads (wakes.mjs).
    const holds = immediateReleases && await read(join(config.folder, 'passes', 'release-dispositions.json'));
    const record = join(config.folder, existsSync(join(config.folder, 'record')) ? 'record' : 'operations');
    const intake = holds && await readText(join(record, 'manager-jobs.md'));
    const requested = queueRequests(handover, queueWakes(handover, events, immediateReleases));
    const queued = intake ? queueReleaseAnswers(intake, holds, requested) : requested;
    if (queued !== events) await saveEvents(queued);
    const sessions = Array.isArray(handover.sessions) ? handover.sessions : [];
    const setup = !previous && !sessions.some(row => row.session.startsWith('setup-') && row.state === 'finished');
    if (Date.now() >= nextApps) {
     try {
      const listed = await business('installations.list');
      if (Array.isArray(listed?.apps)) apps = listed.apps;
     } catch (error) { if (error.ended) throw error; }
     nextApps = Date.now() + healthMs;
    }
    const sources = toolSources(apps);
    if (!setup && sources.length && Date.now() >= nextToolPoll) {
     nextToolPoll = Date.now() + toolPollMs;
     const results = await pollToolEvents(sources, business, access, stop.signal);
     if (stop.signal.aborted) break;
     const at = new Date().toISOString();
     for (const result of results) {
      if (result.ended) throw Object.assign(Error('Business disconnected this computer.'), { ended: true });
      const { tool, readable, code } = result, reason = readable ? null : result.reason;
      const watch = receipt.watches[tool] ??= { polls: 0, fulfilled: 0, fulfilled_at: null, failed_at: null, reason: null };
      Object.assign(watch, { polls: watch.polls + 1 }, readable ? { fulfilled: watch.fulfilled + 1, fulfilled_at: at } : { failed_at: at, reason });
      const state = readable ? 'readable' : code ?? reason;
      if (available.get(result.app) !== state) {
       console.log(`${at} The ${tool} tool watch (starter ${process.pid}) is ${readable ? 'reading the paired door' : `waiting for a readable paired door (${reason})`}.`);
      }
      available.set(result.app, state);
     }
     await save(watchFile, receipt).catch(() => console.error('The Business starter could not save its tool watch receipt.'));
     const detected = queueToolEvents(events, results.map(result => result.events));
     if (detected !== events) await saveEvents(detected);
    }
    if (beside?.done) {
     await settle(beside);
     beside = undefined;
    }
    if (worker?.done) {
     const { kind, session, code } = worker;
     if (kind === 'setup') {
      const state = sessions.find(row => row.session === session)?.state;
      const reported = terminal.has(state);
      if (!reported) await report(session, 'working', 'This setup session ended before its final report. Your background agent will start again shortly.');
      if (reported && code === 0) await finishPass(worker);
      else if (code !== exhausted) retryAt = Date.now() + retryMs;
      worker = undefined;
      // Only a finished report for this setup makes this turn's setup decision safe for a queued request.
      if (code !== 0 || state !== 'finished' || !events.pending.some(row => row.reason === 'owner_request')) continue;
     } else {
      await settle(worker);
      worker = undefined;
      // A job's effect is compared with a handover read after it ended.
      if (kind === 'job') continue;
     }
    }
    // A filed job runs alone: it starts when nothing else runs, nothing new starts before it, and nothing starts
    // beside it. One a former starter started keeps its window while that starter supervises it, and is then held.
    // An unbound job (its binding gone or changed) never starts and holds nothing back.
    // What a lost job runner left is settled by proof (manager-job.py release): a claim it took is held, never started
    // later, and its locks are released so queued work resumes.
    const jobs = await jobStatus(config);
    if (worker?.kind === 'job') continue;
    if (jobs?.some(job => job.state === 'dispatched' || job.stranded)) {
     await reconcileJobs(config);
     continue;
    }
    for (const job of jobs?.filter(job => job.state === 'terminal') ?? []) {
     const taken = await settleJob(config, job, handover, previous);
     if (taken) await saveProgress({ ...previous, ...taken });
    }
    const armed = setup ? undefined : jobs?.find(job => job.state === 'armed');
    if (armed && Date.now() >= jobRetryAt) {
     if (!worker && !beside) worker = begin('job', runJob(config, armed.id), { job: armed.id });
     continue;
    }
    const jobHolds = await heldCursors(config, jobs);
    // Only immediate intake checks before setup. An existing request can still drain in either mode.
    const setupDeferred = immediateReleases && setup && companyLauncher && !worker && !await launcherReady();
    if (stop.signal.aborted) break;
    // The installer consumes a request after its attempt. A request left behind by a busy lock is still due.
    const asked = worker || beside ? null : await lstat(join(config.folder, 'work', 'rer-update')).catch(() => null);
    if (asked?.isFile()) {
     const unlock = await takeLock(config);
     if (unlock) {
      await unlock();
      // A sealed starter cannot write sandbox/rer: it ends here and the service starts it again through seal.py.
      if (process.env.STARTER_SEALED) { process.exitCode = restart; return; }
      await updateRer(config).completed;
      launcherRetryAt = 0;
      if (immediateReleases) await noteRer();
     }
    }
    if (setupDeferred) continue;
    if ((!worker || !beside) && Date.now() >= retryAt) {
     if (Date.now() >= nextHealth) {
      if (apps) health = await watchTools(apps);
      nextHealth = Date.now() + healthMs;
     }
     if (stop.signal.aborted) break;
     const watchConfigured = immediateReleases && existsSync(join(config.folder, 'release-watch.json'));
     const readyAt = await poolReadyAt(config);
     const untilReady = readyAt - Date.now();
     if (untilReady > 0) {
      pollDelay = Math.min(pollDelay, untilReady);
      // Every connection is out of quota: the Business says so once, with the time work starts again.
      if (untilReady > tellLimitMs && readyAt !== toldLimit) {
       const until = new Date(readyAt).toISOString();
       try {
        await report(`agent-limits-${Math.round(readyAt / 1000)}`, 'waiting', `Every AI account this company may use is at its limit. Work starts again by itself on ${until.slice(0, 10)} at ${until.slice(11, 16)} UTC.`);
        toldLimit = readyAt;
        console.log(`${new Date().toISOString()} Every agent connection is at its limit until ${until}.`);
       } catch (error) { if (error.ended) throw error; }
      }
      // Keep polling public release metadata on schedule while every agent is cooling down.
      if (!worker && !setup && watchConfigured && Date.now() >= nextRelease) {
       nextRelease = Math.min(Date.now() + releaseMs, readyAt);
       worker = begin('release', watchReleases(config, true));
      }
      continue;
     }
     const toolEvents = events.pending.filter(row => row.reason === 'tool_event').slice(0, 10);
     if (!setup && !beside && toolEvents.length) beside = begin('specialist', runSpecialists(config, toolEvents), { toolEvents });
     if (worker) continue;
     // A finished setup can already be in the Business when a starter restarts before saving its local snapshot.
     const firstManagement = previous?.firstManagementPending || (!previous && !setup);
     const pending = events.pending.filter(row => row.reason !== 'tool_event' && (row.reason !== 'release' || (watchConfigured && !firstManagement)));
     const releasePending = watchConfigured && events.pending.some(row => row.reason === 'release');
     // A chosen tool whose door the Business will not open for this computer yet (not paired) is the manager's to pair.
     const { reasons, next, daily } = applyHold(nextWork(handover, health, previous, Date.now(), releasePending, Object.fromEntries(available), immediateReleases), jobHolds, previous);
     if (firstManagement) reasons.push('First management after setup: read what each tool saved and finish the first work still waiting');
     const intakeDue = !immediateReleases && (daily || previous?.releaseIntakePending === true);
     const watchDue = watchConfigured && Date.now() >= nextRelease;
     // Company work can wake the manager between daily intakes without authorizing a launcher check.
     const launcherDue = immediateReleases ? watchDue || pending.length > 0 || reasons.length > 0 : intakeDue;
     const scope = !setup && await companyWork(config.folder, record, handover, apps, previous, next, reasons);
     const ready = !setup && launcherDue && await launcherReady();
     if (stop.signal.aborted) break;
     const event = pending.find(row => ready || !releaseWakes.has(row.reason));
     const passReasons = ready ? reasons : reasons.filter(reason => reason !== catalogueRelease);
     if (!ready && immediateReleases && previous) next.releases = previous.releases;
     // Daily company work can finish on schedule. Keep release intake due until its own pass succeeds.
     if (intakeDue && !ready) next.releaseIntakePending = true;
     if (intakeDue && ready && !daily) passReasons.push('Daily tool release intake is due');
     // A saved snapshot means setup is done; a company that predates the starter seeds one (README).
     if (setup) {
      const unlock = await takeLock(config);
      if (unlock) {
       const session = 'setup-' + randomUUID();
       try { await report(session, 'started', 'Your background agent is starting setup.'); } catch (error) { await unlock(); throw error; }
       if (stop.signal.aborted) { await unlock(); break; }
       worker = begin('setup', startSetup(config, session, reasons, unlock), { session, next });
      }
     } else if (event?.reason === 'release') {
      nextRelease = Date.now() + releaseMs;
      worker = begin('release', watchReleases(config), { event, next: previous && { ...previous, releases: next.releases } });
     } else if (event || passReasons.length) {
      // Every other queued owner answer or new work rides on this pass instead of waking one pass each.
      const also = events.pending.filter(row => row !== event && handoverWakes.has(row.reason));
      worker = begin('pass', runPass(config, passReasons, event, also, daily || (intakeDue && ready), ready, scope), { event, also, next, record });
     } else {
      if (JSON.stringify(previous) !== JSON.stringify(next)) await saveProgress(next);
      if (watchDue && ready) {
       nextRelease = Date.now() + releaseMs;
       worker = begin('release', watchReleases(config));
      }
     }
    }
   } catch (error) {
    if (error.ended) { console.log('Business disconnected this computer.'); return; }
    if (stop.signal.aborted) break;
    if (!readHandover) pollDelay = Math.min(retryMs, pollDelay * 2);
    console.error(`${new Date().toISOString()} The Business starter (${process.pid}) could not complete a check (${failure(error)}). It will retry.`);
   }
  }
 } finally {
  await stopWorker();
  process.off('SIGINT', finish);
  process.off('SIGTERM', finish);
 }
}

run(process.argv[2]).catch(() => { console.error('The Business starter could not load or save its private settings.'); process.exitCode = 1; });
