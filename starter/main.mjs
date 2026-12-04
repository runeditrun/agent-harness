import { randomUUID } from 'node:crypto';
import { existsSync } from 'node:fs';
import { lstat, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { call, linkPack, runPass, startSetup, takeLock, watchReleases } from './processes.mjs';
import { watchTools } from './health.mjs';
import { nextWork } from './wakes.mjs';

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
 await linkPack(config);
 const stop = new AbortController();
 const finish = () => stop.abort();
 process.on('SIGINT', finish);
 process.on('SIGTERM', finish);
 const report = (session, state, words) => call(config, 'session.report', ['--session', session, '--state', state, '--words', words]);
 let previous = await read(snapshot), worker, health = previous?.health ?? {}, nextHealth = 0, nextRelease = 0, retryAt = 0;
 const begin = (kind, work, fields = {}) => {
  worker = { ...work, ...fields, kind, done: false, code: -1 };
  const active = worker;
  work.completed.then(code => { active.code = code; active.done = true; });
 };
 try {
  while (!stop.signal.aborted) {
   try {
    const handover = await call(config, 'read_handover');
    if (typeof handover?.stopped !== 'boolean') throw Error('Business returned an invalid handover.');
    const sessions = Array.isArray(handover.sessions) ? handover.sessions : [];
    if (handover.stopped) {
     if (worker && !worker.cancelled) { worker.cancelled = true; worker.stop(); }
     if (previous && !previous.paused) {
      previous = { ...previous, paused: true };
      await save(snapshot, previous);
     }
    }
    if (worker?.done) {
     const { kind, session, code, next, cancelled } = worker;
     worker = undefined;
     const counted = !cancelled && !handover.stopped;
     if (kind === 'setup') {
      const reported = terminal.has(sessions.find(row => row.session === session)?.state);
      if (counted && !reported) await report(session, 'working', 'This setup session ended before its final report. Your background agent will start again shortly.');
      if (counted && reported && code === 0) {
       previous = next;
       await save(snapshot, previous);
      } else if (!cancelled) retryAt = Date.now() + retryMs;
     } else if (kind === 'pass') {
      if (counted && code === 0) {
       previous = next;
       await save(snapshot, previous);
      } else if (!cancelled && code !== busy) retryAt = Date.now() + retryMs;
     }
    }
    if (!handover.stopped && !worker && Date.now() >= retryAt) {
     if (Date.now() >= nextHealth) {
      try {
       const { apps } = await call(config, 'installations.list');
       if (Array.isArray(apps)) health = await watchTools(apps);
      } catch (error) { if (error.ended) throw error; }
      nextHealth = Date.now() + healthMs;
     }
     const { reasons, next } = nextWork(handover, health, previous);
     // A saved snapshot means setup is done; a company that predates the starter seeds one (README).
     const setup = !previous && !sessions.some(row => row.session.startsWith('setup-') && row.state === 'finished');
     if (reasons.length && setup) {
      const unlock = await takeLock(config);
      if (unlock) {
       const session = 'setup-' + randomUUID();
       try { await report(session, 'started', 'Your background agent is starting setup.'); } catch (error) { await unlock(); throw error; }
       if (stop.signal.aborted) { await unlock(); break; }
       begin('setup', startSetup(config, session, reasons, unlock), { session, next });
      }
     } else if (reasons.length) {
      begin('pass', runPass(config, reasons), { next });
     } else {
      if (JSON.stringify(previous) !== JSON.stringify(next)) {
       await save(snapshot, next);
       previous = next;
      }
      if (Date.now() >= nextRelease && existsSync(join(config.folder, 'release-watch.json'))) {
       nextRelease = Date.now() + releaseMs;
       begin('release', watchReleases(config));
      }
     }
    }
   } catch (error) {
    if (error.ended) { console.log('Business disconnected this computer.'); return; }
    console.error('The Business starter could not complete a check. It will retry.');
   }
   await delay(pollMs, undefined, { signal: stop.signal }).catch(error => { if (!stop.signal.aborted) throw error; });
  }
 } finally {
  worker?.stop();
  await worker?.completed;
  process.off('SIGINT', finish);
  process.off('SIGTERM', finish);
 }
}

run(process.argv[2]).catch(() => { console.error('The Business starter could not load or save its private settings.'); process.exitCode = 1; });
