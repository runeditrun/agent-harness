import { randomUUID } from 'node:crypto';
import { existsSync } from 'node:fs';
import { lstat, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { dirname, join, resolve } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { call, linkPack, runPass, runDraftAdoption, runSpecialists, startSetup, takeLock, watchReleases } from './processes.mjs';
import { enqueue, nextSpecialist, privateJson } from './specialist-work.mjs';
import { pollIncidentNotes } from './incident-note-work.mjs';
import { collectDraftWork } from './draft-work-source.mjs';
import { collectSpoolWork } from './spool-source.mjs';
import { watchTools } from './health.mjs';
import { nextWork, queueRequests, queueWakes } from './wakes.mjs';
import { pollToolEvents, queueToolEvents, toolPollMs, toolSources } from './tool-events.mjs';

const pollMs = 30_000, healthMs = 5 * 60_000, releaseMs = 10 * 60_000, retryMs = 5 * 60_000;
const terminal = new Set(['finished', 'stopped', 'waiting']);
const busy = 75, exhausted = 76;
const watchSeats = { check_down: 'uptime', alert_raised: 'oncall' };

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
async function read(path) {
 try { return JSON.parse(await readFile(path, 'utf8')); }
 catch (error) { if (error.code === 'ENOENT') return null; throw error; }
}

// The starter reports only started and working: a finished or stopped report can mail the owner, and those are the agent's.
async function run(file) {
 const info = await lstat(file);
 if (!info.isFile() || info.uid !== process.getuid() || (info.mode & 0o077)) throw Error('Starter settings must be a private file owned by this user.');
 const config = await read(file), snapshot = join(dirname(file), 'starter-wakes.json');
 config.settingsFile = resolve(file);
 const eventFile = join(dirname(file), 'starter-events.json');
 // The watch receipt: this process's own count of fulfilled polls per watch, so a timed preflight can attribute one to it.
 const watchFile = join(dirname(file), 'starter-watch.json');
 const receipt = { pid: process.pid, started_at: new Date().toISOString(), watches: {} };
 const sources = await toolSources(config.folder).catch(() => {
  console.error('The Business starter could not load its tool watch settings.');
  return [];
 });
 const available = new Map(), specialistRetry = new Map(), lastSeedTry = new Map();
 let nextAdoptionPoll = 0, nextDraftPoll = 0, nextToolPoll = 0, nextSpoolPoll = 0, nextNotePoll = 0;
 await linkPack(config);
 let previous = await read(snapshot), events = await read(eventFile) ?? { seen: {}, pending: [] };
 let yieldToOrdinary = false;
 let worker, health = previous?.health ?? {}, nextHealth = 0, nextRelease = 0, retryAt = 0, pollDelay = pollMs;
 const stop = new AbortController();
 const finish = () => stop.abort();
 process.on('SIGINT', finish);
 process.on('SIGTERM', finish);
 const business = (tool, args, signal = stop.signal) => call(config, tool, args, signal);
 const report = (session, state, words) => business('session.report', ['--session', session, '--state', state, '--words', words]);
 const saveProgress = async next => { await save(snapshot, next); previous = next; };
 const saveEvents = async next => { await save(eventFile, next); events = next; };
 const lampQueued = new WeakSet();
 const routeToolEvents = async (detected, admissions) => {
  if (!admissions || typeof admissions !== 'object' || Array.isArray(admissions)) return detected;
  const holdAll = Object.keys(admissions).length === 0;
  const pending = [];
  for (const row of detected.pending) {
   if (row.reason !== 'tool_event' || !Object.hasOwn(watchSeats, row.kind)) {
    pending.push(row);
    continue;
   }
   const seed = watchSeats[row.kind], seat = admissions[seed];
   const source = sources.find(source => source.seed === seed);
   const privateRead = holdAll || (source && seat?.origin === source.origin && seat?.installationId === source.installation_id);
   if (seed === 'uptime' && (holdAll || admissions.lamp) && !lampQueued.has(row)) {
    await enqueue(config.folder, 'lamp', row.at, row.key);
    lampQueued.add(row);
   }
   // Let an outstanding legacy pass acknowledge the rows it already owns.
   if (privateRead && !worker?.toolEvents?.includes(row)) await enqueue(config.folder, seed, row.at, row.key);
   else pending.push(row);
  }
  return pending.length === detected.pending.length ? detected : { ...detected, pending };
 };
 const finishPass = async ({ next, event, toolEvents }, paused = false) => {
  if (next) await saveProgress(paused ? { ...next, paused: true } : next);
  const handled = new Set(toolEvents ?? (event ? [event] : []));
  if (handled.size) await saveEvents({ ...events, pending: events.pending.filter(row => !handled.has(row)) });
 };
 const stopWorker = async (paused = false) => {
  if (!worker) return;
  // Only acknowledge a wake that succeeded before cancellation, even if a worker handles TERM and exits zero.
  const finishedEvent = worker.done && worker.code === 0 && (worker.event || worker.toolEvents);
  worker.stop();
  await worker.completed;
  if (finishedEvent) {
   try { await finishPass(worker, paused); }
   catch { console.error('The Business starter could not save its completed wake.'); return; }
  }
  worker = undefined;
 };
 const begin = (kind, work, fields = {}) => {
  yieldToOrdinary = Boolean(fields.specialistWork);
  worker = { ...work, ...fields, kind, done: false, code: -1 };
  const active = worker;
  work.completed.then(code => { active.code = code; active.done = true; });
 };
 try {
  for (let wait = 0; !stop.signal.aborted; wait = pollDelay) {
   await delay(wait, undefined, { signal: stop.signal }).catch(error => { if (!stop.signal.aborted) throw error; });
   if (stop.signal.aborted) break;
   let readHandover = false;
   try {
    const handover = await business('read_handover');
    if (typeof handover?.stopped !== 'boolean') throw Error('Business returned an invalid handover.');
    if (stop.signal.aborted) break;
    readHandover = true;
    pollDelay = pollMs;
    if (handover.stopped) {
     await stopWorker(true);
     if (previous && !previous.paused) {
      await saveProgress({ ...previous, paused: true }).catch(() => {
       console.error('The Business starter could not save its pause state.');
      });
     }
     continue;
    }
    const settings = await privateJson(file);
    const admissions = settings.specialists;
    const managedSpool = Object.hasOwn(settings, 'spoolInstallerSetup');
    const queued = queueRequests(handover, queueWakes(handover, events));
    if (queued !== events) await saveEvents(queued);
    const sessions = Array.isArray(handover.sessions) ? handover.sessions : [];
    const setup = !previous && !sessions.some(row => row.session.startsWith('setup-') && row.state === 'finished');
    let admitted;
    if (!setup && sources.length && Date.now() >= nextToolPoll) {
     nextToolPoll = Date.now() + toolPollMs;
     const results = await pollToolEvents(sources, business, stop.signal);
     if (stop.signal.aborted) break;
     admitted = [];
     const at = new Date().toISOString();
     for (const [index, result] of results.entries()) {
      if (result.reason?.ended) throw result.reason;
      const seed = sources[index].seed, ok = result.status === 'fulfilled', reason = ok ? null : result.reason?.reason ?? 'unknown';
      const watch = receipt.watches[seed] ??= { polls: 0, fulfilled: 0, fulfilled_at: null, failed_at: null, reason: null };
      Object.assign(watch, { polls: watch.polls + 1 }, ok ? { fulfilled: watch.fulfilled + 1, fulfilled_at: at } : { failed_at: at, reason });
      if (available.get(seed) !== ok) {
       console.log(`${at} The ${seed} tool watch (starter ${process.pid}) is ${ok ? 'reading the paired door' : `waiting for a readable paired door (${reason})`}.`);
      }
      available.set(seed, ok);
      if (ok) admitted.push(result.value);
     }
     await save(watchFile, receipt).catch(() => console.error('The Business starter could not save its tool watch receipt.'));
    }
    const setupCompleted = worker?.done && worker.kind === 'setup';
    if (worker?.done) {
     const { kind, session, code, next, event } = worker;
     if (kind === 'setup') {
      const reported = terminal.has(sessions.find(row => row.session === session)?.state);
      if (!reported) await report(session, 'working', 'This setup session ended before its final report. Your background agent will start again shortly.');
      if (reported && code === 0) await saveProgress(next);
      else if (code !== exhausted) retryAt = Date.now() + retryMs;
     } else if (kind === 'adoption') {
      nextAdoptionPoll = code === busy ? 0 : Date.now() + toolPollMs;
     } else if (worker.specialistWork) {
      // A held door leaves its own work pending. It cannot delay other seats,
      // publisher checks or a timed release disposition.
      if (code === 0) specialistRetry.delete(worker.specialistWork.handle);
      else specialistRetry.set(worker.specialistWork.handle, Date.now() + (code === busy ? 0 : toolPollMs));
     } else if (code === 0) {
      await finishPass(worker);
     } else if (code === exhausted && kind === 'release') {
      nextRelease = Math.min(nextRelease, await poolReadyAt(config));
     } else if (code !== exhausted && code !== busy && (kind === 'pass' || kind === 'specialist' || event)) {
      retryAt = Date.now() + retryMs;
     }
     worker = undefined;
    }
    // Save private queue entries before removing their legacy pending rows.
    const detected = admitted ? queueToolEvents(events, admitted) : events;
    const routed = await routeToolEvents(detected, admissions);
    if (routed !== events) await saveEvents(routed);
    // The next turn derives scheduling from the state the setup just saved.
    if (setupCompleted) continue;
    // Only the post-cut operator arms this installation. The native envelope
    // survives a missed event or a restart. Stop watching once custody is promoted.
    if (!setup && !worker && settings.happyToHelpRelease?.adoption?.revision === 1 &&
        Date.now() >= nextAdoptionPoll && (!admissions?.happytohelp || !settings.nativeDraftSetup || !existsSync(join(config.folder,'passes','native-draft-grant.json')))) {
     begin('adoption', runDraftAdoption(config));
    }
    if (!setup && !worker && (admissions?.uptime?.incidentNote || admissions?.oncall?.incidentNote) && Date.now() >= nextNotePoll) {
     const unlock = await takeLock(config);
     if (unlock) {
      try {
       nextNotePoll = Date.now() + toolPollMs;
       const seats = (await privateJson(file)).specialists;
       if ((await business('read_handover')).stopped !== false) continue;
       await pollIncidentNotes(config.folder, seats, stop.signal);
      } finally { await unlock(); }
     }
    }
    if (!setup && !worker && admissions?.happytohelp?.draftWork && Date.now() >= nextDraftPoll) {
     const unlock = await takeLock(config);
     if (unlock) {
      let fulfilled = false;
      try {
       fulfilled = await collectDraftWork(config, file, business, stop.signal);
      } catch (error) {
       if (error.ended) throw error;
      } finally { await unlock(); }
      if (stop.signal.aborted) break;
      // Record a successful observation only after the private insert commits.
      nextDraftPoll = Date.now() + toolPollMs;
      const at = new Date().toISOString();
      const watch = receipt.watches.happytohelp ??= { polls: 0, fulfilled: 0, fulfilled_at: null, failed_at: null, reason: null };
      watch.polls++;
      Object.assign(watch, fulfilled ? { fulfilled: watch.fulfilled + 1, fulfilled_at: at } :
       { failed_at: at, reason: 'draft-work:unavailable' });
      await save(watchFile, receipt).catch(() => console.error('The Business starter could not save its tool watch receipt.'));
     }
    }
    if (!worker && Date.now() >= retryAt) {
     if (Date.now() >= nextHealth) {
      try {
       const { apps } = await business('installations.list');
       if (Array.isArray(apps)) health = await watchTools(apps);
      } catch (error) { if (error.ended) throw error; }
      nextHealth = Date.now() + healthMs;
     }
     if (stop.signal.aborted) break;
     const watchConfigured = existsSync(join(config.folder, 'release-watch.json'));
     const readyAt = await poolReadyAt(config);
     const untilReady = readyAt - Date.now();
     if (untilReady > 0) {
      pollDelay = Math.min(pollDelay, untilReady);
      // Keep polling public release metadata on schedule while every agent is cooling down.
      if (!setup && watchConfigured && Date.now() >= nextRelease) {
       nextRelease = Math.min(Date.now() + releaseMs, readyAt);
       begin('release', watchReleases(config, true));
      }
      continue;
     }
     const event = events.pending.find(row => row.reason !== 'tool_event' && (row.reason !== 'release' || watchConfigured));
     const toolEvents = events.pending.filter(row => row.reason === 'tool_event').slice(0, 10);
     const releasePending = watchConfigured && events.pending.some(row => row.reason === 'release');
     const { reasons, next } = nextWork(handover, health, previous, Date.now(), releasePending);
     const dueRelease = watchConfigured && Date.now() >= nextRelease;
     const pendingSeat = () => nextSpecialist(config.folder, admissions, specialistRetry, lastSeedTry, managedSpool);
     let specific = (admissions || managedSpool) && !setup ? await pendingSeat() : null;
     if ((!specific || yieldToOrdinary) && !setup && !event && !reasons.length && !dueRelease &&
         (managedSpool ? settings.spoolInstallerSetup?.observeAfter : admissions?.spool?.observeAfter) &&
         Date.now() >= nextSpoolPoll) {
      nextSpoolPoll = Date.now() + toolPollMs;
      const unlock = await takeLock(config);
      if (unlock) {
       try {
        await collectSpoolWork(config, file, business, stop.signal);
       } catch (error) {
        if (error.ended) throw error;
        // Source or authority can reopen independently of other seats.
       } finally { await unlock(); }
       specific = await pendingSeat();
      }
     }
     // A saved snapshot means setup is done; a company that predates the starter seeds one (README).
     if (setup) {
      const unlock = await takeLock(config);
      if (unlock) {
       const session = 'setup-' + randomUUID();
       try { await report(session, 'started', 'Your background agent is starting setup.'); } catch (error) { await unlock(); throw error; }
       if (stop.signal.aborted) { await unlock(); break; }
       begin('setup', startSetup(config, session, reasons, unlock), { session, next });
      }
     } else if (toolEvents.length) {
      begin('specialist', runSpecialists(config, toolEvents), { toolEvents });
     } else if (event?.reason === 'release') {
      nextRelease = Date.now() + releaseMs;
      begin('release', watchReleases(config), { event, next: previous && { ...previous, releases: next.releases } });
     } else if (specific && (!yieldToOrdinary || !(event || reasons.length || dueRelease))) {
      lastSeedTry.set(specific.seed, Date.now());
      begin('specialist', runSpecialists(config, specific.handle), { specialistWork: specific });
     } else if (event || reasons.length) {
      begin('pass', runPass(config, reasons, event), { event, next });
     } else {
      if (JSON.stringify(previous) !== JSON.stringify(next)) await saveProgress(next);
      if (dueRelease) {
       nextRelease = Date.now() + releaseMs;
       begin('release', watchReleases(config));
      }
     }
    }
   } catch (error) {
    if (error.ended) { console.log('Business disconnected this computer.'); return; }
    if (stop.signal.aborted) break;
    if (!readHandover) pollDelay = Math.min(retryMs, pollDelay * 2);
    console.error('The Business starter could not complete a check. It will retry.');
   }
  }
 } finally {
  await stopWorker();
  process.off('SIGINT', finish);
  process.off('SIGTERM', finish);
 }
}

run(process.argv[2]).catch(() => { console.error('The Business starter could not load or save its private settings.'); process.exitCode = 1; });
