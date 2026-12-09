import { randomUUID } from 'node:crypto';
import { existsSync } from 'node:fs';
import { lstat, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { call, linkPack, runPass, runSpecialists, startSetup, takeLock, watchReleases } from './processes.mjs';
import { watchTools } from './health.mjs';
import { nextWork, queueWakes } from './wakes.mjs';
import { pollToolEvents, queueToolEvents, toolPollMs, toolSources } from './tool-events.mjs';

const pollMs = 30_000, healthMs = 5 * 60_000, releaseMs = 10 * 60_000, retryMs = 5 * 60_000;
const terminal = new Set(['finished', 'stopped', 'waiting']);
const busy = 75;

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
 const eventFile = join(dirname(file), 'starter-events.json');
 const available = new Map(), access = new Map();
 let apps, nextApps = 0, nextToolPoll = 0;
 await linkPack(config);
 let previous = await read(snapshot), events = await read(eventFile) ?? { seen: {}, pending: [] };
 // A start (a new harness, a reboot) retries each closed tool door once: what was fixed since may open it.
 if (previous?.closedDoors) previous = { ...previous, closedDoors: [] };
 let worker, health = previous?.health ?? {}, nextHealth = 0, nextRelease = 0, retryAt = 0, pollDelay = pollMs;
 const stop = new AbortController();
 const finish = () => stop.abort();
 process.on('SIGINT', finish);
 process.on('SIGTERM', finish);
 const business = (tool, args, signal = stop.signal) => call(config, tool, args, signal);
 const report = (session, state, words) => business('session.report', ['--session', session, '--state', state, '--words', words]);
 const saveProgress = async next => { await save(snapshot, next); previous = next; };
 const saveEvents = async next => { await save(eventFile, next); events = next; };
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
    const queued = queueWakes(handover, events);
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
     for (const result of results) {
      if (result.ended) throw Object.assign(Error('Business disconnected this computer.'), { ended: true });
      const state = result.readable ? 'readable' : result.refusal;
      if (available.get(result.app) !== state) console.log(`The ${result.app} tool watch is ${result.readable ? 'reading the paired door' : `waiting for a readable paired door (${result.refusal})`}.`);
      available.set(result.app, state);
     }
     const detected = queueToolEvents(events, results.map(result => result.events));
     if (detected !== events) await saveEvents(detected);
    }
    if (worker?.done) {
     const { kind, session, code, next, event } = worker;
     if (kind === 'setup') {
      const reported = terminal.has(sessions.find(row => row.session === session)?.state);
      if (!reported) await report(session, 'working', 'This setup session ended before its final report. Your background agent will start again shortly.');
      if (reported && code === 0) await saveProgress(next);
      else retryAt = Date.now() + retryMs;
     } else if (code === 0) {
      await finishPass(worker);
     } else if (code !== busy && (kind === 'pass' || kind === 'specialist' || event)) {
      retryAt = Date.now() + retryMs;
     }
     worker = undefined;
    }
    if (!worker && Date.now() >= retryAt) {
     if (Date.now() >= nextHealth) {
      if (apps) health = await watchTools(apps);
      nextHealth = Date.now() + healthMs;
     }
     if (stop.signal.aborted) break;
     const watchConfigured = existsSync(join(config.folder, 'release-watch.json'));
     const event = events.pending.find(row => row.reason !== 'tool_event' && (row.reason !== 'release' || watchConfigured));
     const toolEvents = events.pending.filter(row => row.reason === 'tool_event').slice(0, 10);
     const releasePending = watchConfigured && events.pending.some(row => row.reason === 'release');
     // A chosen tool whose door the Business will not open for this computer yet (not paired) is the manager's to pair.
     const { reasons, next } = nextWork(handover, health, previous, Date.now(), releasePending, Object.fromEntries(available));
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
     } else if (event || reasons.length) {
      begin('pass', runPass(config, reasons, event), { event, next });
     } else {
      if (JSON.stringify(previous) !== JSON.stringify(next)) await saveProgress(next);
      if (Date.now() >= nextRelease && watchConfigured) {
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
