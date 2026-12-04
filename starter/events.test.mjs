import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdir, mkdtemp, readFile, rm, rmdir, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { nextWork } from './wakes.mjs';

async function until(check, signal) {
 for (;;) {
  if (await check().catch(error => {
   if (error.code === 'ENOENT') return false;
   throw error;
  })) return;
  await delay(50, undefined, { signal });
 }
}

test('the starter queues an owner answer behind the pass lock and consumes repeated handovers once', { timeout: 85_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'starter-wake-'));
 const folder = join(root, 'company'), bin = join(root, 'bin');
 const settings = join(root, 'starter.json'), rer = join(root, 'rer.mjs'), agent = join(bin, 'claude');
 const calls = join(folder, 'calls'), prompts = join(folder, 'prompts'), handoverPath = join(folder, 'handover.json');
 const lock = join(folder, 'passes', '.lock'), eventFile = join(root, 'starter-events.json');
 let service, exited;
 t.after(async () => {
  service?.kill('SIGTERM');
  await exited;
  await rm(root, { recursive: true, force: true });
 });
 await mkdir(lock, { recursive: true });
 await mkdir(bin);
 const event = { reason: 'owner_answer', at: new Date().toISOString() };
 const baseline = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [] };
 await writeFile(handoverPath, JSON.stringify({ ...baseline, wake: [event] }));
 await writeFile(join(root, 'starter-wakes.json'), JSON.stringify(nextWork(baseline, {}, null).next));
 await writeFile(rer, `import { appendFileSync, readFileSync } from 'node:fs';
const [, , area, command, tool, ...args] = process.argv;
if (area !== 'business' || command !== 'call' || args.join() !== '--json') process.exit(1);
appendFileSync('calls', tool + '\\n');
process.stdout.write(tool === 'read_handover' ? readFileSync('handover.json') : '{"apps":[]}');
`);
 await writeFile(agent, '#!/bin/bash\n{ cat; echo; } >> prompts\n', { mode: 0o755 });
 await writeFile(settings, JSON.stringify({
  folder, harness: fileURLToPath(new URL('..', import.meta.url)), agent: { kind: 'claude', bin: agent },
  node: process.execPath, rer, origin: 'https://business.example', env: { HOME: root, PATH: process.env.PATH },
 }), { mode: 0o600 });
 const start = () => {
  service = spawn(process.execPath, [fileURLToPath(new URL('main.mjs', import.meta.url)), settings], { stdio: 'ignore' });
  exited = new Promise(resolve => service.once('close', resolve));
 };

 start();
 await until(() => stat(join(folder, 'passes', 'skipped.log')), t.signal);
 await assert.rejects(stat(prompts), { code: 'ENOENT' });
 await rmdir(lock);
 await until(async () => !JSON.parse(await readFile(eventFile, 'utf8')).pending.length, t.signal);
 service.kill('SIGTERM');
 assert.equal(await exited, 0);
 const input = await readFile(prompts, 'utf8');
 assert.ok(input.includes(`Business handover wake: ${JSON.stringify(event)}`));
 assert.equal(input.split('Business handover wake:').length - 1, 1);
 assert.ok((await readFile(calls, 'utf8')).split('\n').filter(tool => tool === 'read_handover').length >= 3);

 // The same retained wake is still present after the service restarts and sees Stop.
 await writeFile(handoverPath, JSON.stringify({ ...baseline, stopped: true, wake: [event] }));
 start();
 await until(async () => JSON.parse(await readFile(join(root, 'starter-wakes.json'), 'utf8')).paused, t.signal);
 service.kill('SIGTERM');
 assert.equal(await exited, 0);
 assert.equal(await readFile(prompts, 'utf8'), input);
 assert.deepEqual(new Set((await readFile(calls, 'utf8')).trim().split('\n')), new Set(['read_handover', 'installations.list']));
});

test('each owner request starts one pass by id across repeated handovers, its wake and a restart, and a closed one is dropped', { timeout: 120_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'starter-request-'));
 const folder = join(root, 'company'), bin = join(root, 'bin');
 const settings = join(root, 'starter.json'), rer = join(root, 'rer.mjs'), agent = join(bin, 'claude');
 const prompts = join(folder, 'prompts'), handoverPath = join(folder, 'handover.json'), eventFile = join(root, 'starter-events.json');
 let service, exited;
 t.after(async () => {
  service?.kill('SIGTERM');
  await exited;
  await rm(root, { recursive: true, force: true });
 });
 await mkdir(bin, { recursive: true });
 await mkdir(folder);
 const at = new Date().toISOString();
 const mine = { id: '0d8f6c1e-3a52-4c7e-9b1a-2f4e5d6c7b8a', words: 'Set our time zone.', asked_at: at, state: 'open', taken_by_this_computer: false };
 const theirs = { id: '7b1c2d3e-4f50-4a6b-8c7d-9e0f1a2b3c4d', words: 'Theirs.', asked_at: at, state: 'working', taken_by_this_computer: false };
 const baseline = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [] };
 // The Business writes new_work in the same batch as the ask: the request's own wake, it must not start a second, generic pass.
 const askWake = new Date(Date.parse(at) + 3).toISOString();
 const asked = { ...baseline, wake: [{ reason: 'new_work', at: askWake }], requests: [mine, theirs] };
 await writeFile(handoverPath, JSON.stringify(asked));
 await writeFile(join(root, 'starter-wakes.json'), JSON.stringify(nextWork(baseline, {}, null).next));
 await writeFile(rer, `import { readFileSync } from 'node:fs';
const [, , area, command, tool, ...args] = process.argv;
if (area !== 'business' || command !== 'call' || args.join() !== '--json') process.exit(1);
process.stdout.write(tool === 'read_handover' ? readFileSync('handover.json') : '{"apps":[]}');
`);
 await writeFile(agent, '#!/bin/bash\n{ cat; echo; } >> prompts\n', { mode: 0o755 });
 await writeFile(settings, JSON.stringify({
  folder, harness: fileURLToPath(new URL('..', import.meta.url)), agent: { kind: 'claude', bin: agent },
  node: process.execPath, rer, origin: 'https://business.example', env: { HOME: root, PATH: process.env.PATH },
 }), { mode: 0o600 });
 const start = () => {
  service = spawn(process.execPath, [fileURLToPath(new URL('main.mjs', import.meta.url)), settings], { stdio: 'ignore' });
  exited = new Promise(resolve => service.once('close', resolve));
 };
 const passes = async () => (await readFile(prompts, 'utf8').catch(() => '')).split(`request ${mine.id}`).length - 1;
 const queue = async () => JSON.parse(await readFile(eventFile, 'utf8'));

 start();
 // The pass is acknowledged on the next poll, which reads the same open request again and adds nothing.
 await until(async () => await passes() === 1 && !(await queue()).pending.length, t.signal);
 // A restart with it still open adds nothing either.
 service.kill('SIGTERM');
 assert.equal(await exited, 0);
 start();
 await delay(3_000, undefined, { signal: t.signal });
 const input = await readFile(prompts, 'utf8');
 assert.equal(await passes(), 1);
 assert.ok(!input.includes(theirs.id) && !input.includes(mine.words) && !input.includes('New work in the Business handover'));
 assert.deepEqual(Object.keys((await queue()).requests), [mine.id]);
 // Closed in the Business: forgotten. Other new work, a minute later, still starts its own pass.
 const later = { reason: 'new_work', at: new Date(Date.parse(at) + 60_000).toISOString() };
 await writeFile(handoverPath, JSON.stringify({ ...asked, wake: [later], requests: [theirs] }));
 await until(async () => !Object.keys((await queue()).requests ?? {}).length && (await readFile(prompts, 'utf8')).includes(JSON.stringify(later)), t.signal);
 service.kill('SIGTERM');
 assert.equal(await exited, 0);
 assert.equal(await passes(), 1);
});
