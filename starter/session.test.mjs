import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { chosenReason, nextWork } from './wakes.mjs';

// The model CLI at the provider edge: it keeps the prompt, and writes the next session time it was told to choose (`choice`).
const manager = String.raw`#!/usr/bin/env node
const fs = require('node:fs');
fs.appendFileSync('prompts', fs.readFileSync(0, 'utf8') + '\n\u0000\n');
if (fs.existsSync('choice')) fs.writeFileSync('record/next-session', fs.readFileSync('choice', 'utf8') + '\n');
`;

test('the manager chooses when its next session starts, and every session sees the skills and tools it keeps', { timeout: 60_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'starter-session-'));
 const folder = join(root, 'company'), bin = join(root, 'bin'), snapshot = join(root, 'starter-wakes.json');
 const settings = join(root, 'starter.json'), rer = join(root, 'rer.mjs'), agent = join(bin, 'claude');
 let service, exited;
 t.after(async () => {
  service?.kill('SIGTERM');
  await exited;
  await rm(root, { recursive: true, force: true });
 });
 await mkdir(join(folder, 'record', 'skills', 'refunds'), { recursive: true });
 await mkdir(join(folder, 'passes'));
 await mkdir(bin);
 await writeFile(join(folder, 'record', 'skills', 'refunds', 'SKILL.md'), '---\nname: refunds\ndescription: Refund a customer through the billing door\n---\nSteps.\n');
 await writeFile(join(folder, 'record', 'skills', 'weekly-numbers.py'), 'print(1)\n');
 const handover = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [] };
 await writeFile(join(folder, 'handover.json'), JSON.stringify(handover));
 await writeFile(rer, `import { readFileSync } from 'node:fs';
const [, , area, command, tool] = process.argv;
if (area !== 'business' || command !== 'call') process.exit(1);
process.stdout.write(tool === 'read_handover' ? readFileSync('handover.json') : '{"apps":[]}');
`);
 await writeFile(agent, manager, { mode: 0o755 });
 await writeFile(settings, JSON.stringify({
  folder, harness: fileURLToPath(new URL('..', import.meta.url)), agent: { kind: 'claude', bin: agent },
  node: process.execPath, rer, origin: 'https://business.example', env: { HOME: root, PATH: process.env.PATH },
 }), { mode: 0o600 });
 const saved = async () => JSON.parse(await readFile(snapshot, 'utf8'));
 const sessions = async () => (await readFile(join(folder, 'prompts'), 'utf8').catch(() => '')).split('\n\u0000\n').filter(Boolean);
 const until = async (what, check) => {
  for (const deadline = Date.now() + 20_000; !await check().catch(() => false);) {
   if (Date.now() >= deadline) assert.fail(what);
   await delay(50, undefined, { signal: t.signal });
  }
 };
 // One session whose chosen time has come; nextAt is what this run of the starter sets. stale is a time already in
 // next-session before it starts.
 const session = async (choice, count, stale) => {
  if (choice) await writeFile(join(folder, 'choice'), choice); else await rm(join(folder, 'choice'), { force: true });
  if (stale) await writeFile(join(folder, 'record', 'next-session'), stale + '\n');
  await writeFile(snapshot, JSON.stringify({ ...nextWork(handover, {}, null).next, nextWakeAt: new Date(Date.now() - 1000).toISOString() }), { mode: 0o600 });
  const startedAt = Date.now();
  service = spawn(process.execPath, ['--import', new URL('./fixtures/short-poll.mjs', import.meta.url).href,
   fileURLToPath(new URL('main.mjs', import.meta.url)), settings], { stdio: 'ignore' });
  exited = new Promise(resolve => service.once('close', resolve));
  await until(`session ${count} saved`, async () => (await sessions()).length === count && Date.parse((await saved()).nextWakeAt) > Date.now());
  // Quiet after: the chosen time is ahead and nothing changed.
  await delay(1500, undefined, { signal: t.signal });
  assert.equal((await sessions()).length, count);
  service.kill('SIGTERM');
  assert.equal(await exited, 0);
  return { startedAt, nextAt: Date.parse((await saved()).nextWakeAt), prompt: (await sessions())[count - 1] };
 };

 // It chose a time two hours on: the next session starts then.
 const later = new Date(Date.now() + 7_200_000).toISOString();
 const first = await session(later, 1);
 assert.equal(first.nextAt, Date.parse(later));
 assert.match(first.prompt, new RegExp(`What woke this session: ${chosenReason}`));
 assert.ok(first.prompt.includes('- refunds/SKILL.md: Refund a customer through the billing door'));
 assert.ok(first.prompt.includes('- weekly-numbers.py'));
 assert.ok(first.prompt.includes(join(folder, 'record', 'next-session')));
 // A time a minute on is taken as a quarter hour; a time from before the session started is no choice: a day after it
 // started.
 const soon = await session(new Date(Date.now() + 60_000).toISOString(), 2);
 assert.ok(soon.nextAt >= soon.startedAt + 15 * 60_000 && soon.nextAt < soon.startedAt + 20 * 60_000);
 const none = await session(null, 3, new Date(Date.now() - 3_600_000).toISOString());
 assert.ok(none.nextAt >= none.startedAt + 86_400_000 - 5000 && none.nextAt <= Date.now() + 86_400_000);
});
