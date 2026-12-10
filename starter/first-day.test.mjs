import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdtemp, readdir, readFile, realpath, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';

test('setup alone wakes first management, and a restart retries it until it succeeds', { timeout: 20_000 }, async t => {
 const folder = await realpath(await mkdtemp(join(tmpdir(), 'first-day-')));
 const harness = fileURLToPath(new URL('..', import.meta.url));
 const env = { HOME: folder, PATH: `${dirname(process.execPath)}:/usr/bin:/bin` };
 const settings = join(folder, 'starter.json');
 const rer = join(folder, 'rer.mjs');
 const agent = join(folder, 'claude');
 const wanted = ['vane', 'pencil', 'happytohelp', 'lamp', 'uptime', 'spool', 'penny'];
 let service, exited, output = '';
 const stop = async () => {
  if (!service) return;
  service.kill('SIGTERM');
  const status = await exited;
  service = undefined;
  assert.deepEqual(status, [0, null]);
 };
 t.after(async () => {
  try { await stop(); } finally { await rm(folder, { recursive: true, force: true }); }
 });

 // Only the Business and provider are simulated. The public starter and guarded manager runner work on the same lock.
 await writeFile(rer, `import { appendFileSync, existsSync, readFileSync, writeFileSync } from 'node:fs';
const tool = process.argv[4], arg = name => process.argv[process.argv.indexOf(name) + 1];
let body = { apps: [] };
if (tool === 'read_handover') {
 appendFileSync('polls', '.');
 body = { stopped: false, hand_off: [], wake: [], wanted: ${JSON.stringify(wanted.map(listing => ({ listing })))},
  sessions: existsSync('setup-session') ? [{ session: readFileSync('setup-session', 'utf8'), state: 'finished' }] : [] };
}
if (tool === 'session.report' && arg('--state') === 'finished') writeFileSync('setup-session', arg('--session'));
console.log(JSON.stringify(body));
`);
 await writeFile(agent, String.raw`#!/usr/bin/env node
const { spawnSync } = require('node:child_process');
const { appendFileSync, existsSync, readFileSync } = require('node:fs');
if (!existsSync('passes/.lock')) process.exit(2);
const prompt = readFileSync(0, 'utf8');
if (process.argv.includes('--append-system-prompt-file')) {
 appendFileSync('turns', 'manager\n');
 process.exitCode = existsSync('allow-success') ? 0 : 1;
} else {
 const session = prompt.match(/setup-[0-9a-f-]{36}/)[0];
 appendFileSync('turns', 'setup\n');
 process.exitCode = spawnSync(process.execPath, [process.env.RER_STARTER_RER, 'business', 'call', 'session.report',
  '--state', 'finished', '--session', session]).status;
}
`, { mode: 0o700 });
 await writeFile(settings, JSON.stringify({ folder, harness, agent: { kind: 'claude', bin: agent }, node: process.execPath,
  rer, origin: 'https://business.example', env }), { mode: 0o600 });
 const start = () => {
  service = spawn(process.execPath, ['--import', new URL('./fixtures/short-poll.mjs', import.meta.url).href,
   join(harness, 'starter', 'main.mjs'), settings], { env, stdio: ['ignore', 'pipe', 'pipe'] });
  service.stdout.on('data', chunk => { output += chunk; });
  service.stderr.on('data', chunk => { output += chunk; });
  exited = once(service, 'close');
 };
 const read = name => readFile(join(folder, name), 'utf8').catch(error => {
  if (error.code === 'ENOENT') return '';
  throw error;
 });
 const until = async (description, check) => {
  const deadline = Date.now() + 4000;
  while (!await check()) {
   if (service.exitCode !== null || Date.now() >= deadline) {
    const logs = (await readdir(join(folder, 'passes')).catch(() => [])).filter(name => name.endsWith('.log'));
    const details = await Promise.all(logs.map(name => read(`passes/${name}`)));
    assert.fail(`${description}: ${await read('turns')} ${output}\n${details.join('\n')}`);
   }
   await delay(25, undefined, { signal: t.signal });
  }
 };

 start();
 await until('first manager starts', async () => (await read('turns')).includes('manager'));
 const failedPolls = (await read('polls')).length;
 await until('starter keeps polling after failure', async () => (await read('polls')).length >= failedPolls + 3);
 await stop();
 assert.equal(await read('turns'), 'setup\nmanager\n');
 await writeFile(join(folder, 'allow-success'), '');
 start();
 await until('first manager retries after restart', async () => (await read('turns')).split('manager').length === 3);
 const polls = (await read('polls')).length;
 await until('starter observes manager success', async () => (await read('polls')).length >= polls + 5);
 await stop();
 start();
 await until('starter polls after success and restart', async () => (await read('polls')).length >= polls + 10);
 await stop();
 assert.equal(await read('turns'), 'setup\nmanager\nmanager\n');
});
