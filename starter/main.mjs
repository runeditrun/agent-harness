import { randomUUID } from 'node:crypto';
import { lstat, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { call, startAgent } from './processes.mjs';
import { watchTools } from './health.mjs';
import { nextWork } from './wakes.mjs';

const pollMs = 30_000, healthMs = 5 * 60_000, retryMs = 5 * 60_000;
const terminal = new Set(['finished', 'stopped', 'waiting']);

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

async function run(file) {
 const info = await lstat(file);
 if (!info.isFile() || info.uid !== process.getuid() || (info.mode & 0o077)) throw Error('Starter settings must be a private file owned by this user.');
 const config = await read(file), snapshot = join(dirname(file), 'starter-wakes.json');
 const stop = new AbortController();
 const finish = () => stop.abort();
 process.on('SIGINT', finish);
 process.on('SIGTERM', finish);
 const report = (session, state, words) => call(config, 'session.report', ['--session', session, '--state', state, '--words', words]);
 let previous = await read(snapshot), worker, health = previous?.health ?? {}, nextHealth = 0, retryAt = 0;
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
     const { session, okay, next, cancelled } = worker;
     const reported = terminal.has(sessions.find(row => row.session === session)?.state);
     if (!handover.stopped && !reported) {
      await report(session, 'stopped', cancelled ? 'The Business paused this agent session.' : 'The background agent ended before it sent a final report.');
     }
     if (okay && reported && !cancelled && !handover.stopped) {
      previous = next;
      await save(snapshot, previous);
     } else if (!cancelled) retryAt = Date.now() + retryMs;
     worker = undefined;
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
     if (reasons.length && !stop.signal.aborted) {
      const setup = !sessions.some(row => row.session.startsWith('setup-') && row.state === 'finished');
      const session = (setup ? 'setup-' : 'manager-') + randomUUID();
      await report(session, 'started', setup ? 'Your background agent is starting setup.' : 'Your background agent is checking the Business.');
      if (stop.signal.aborted) break;
      const agent = startAgent(config, session, setup, reasons);
      worker = { ...agent, session, next, done: false, okay: false };
      const active = worker;
      agent.completed.then(okay => { active.okay = okay; active.done = true; });
     } else if (!reasons.length && JSON.stringify(previous) !== JSON.stringify(next)) {
      await save(snapshot, next);
      previous = next;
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
