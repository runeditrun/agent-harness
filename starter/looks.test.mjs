import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { nextWork } from './wakes.mjs';
import { running } from './fixtures/running.mjs';

test('a look that finds nothing starts no session, and the owner\'s rule, the team\'s answer and a read the manager named start one each', { timeout: 60_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'starter-looks-'));
 const json = async (name, value) => writeFile(join(root, name), JSON.stringify(value), { mode: 0o600 });
 const read = name => readFile(join(root, name), 'utf8').catch(() => '');
 const baseline = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [] };
 let starter, exited;
 t.after(async () => { starter?.kill('SIGTERM'); await exited; await rm(root, { recursive: true, force: true }); });
 await mkdir(join(root, 'record'));
 const line = (name, args) => `look ${JSON.stringify({ name, arguments: args })}`;
 await writeFile(join(root, 'record', 'next-session'), [new Date(Date.now() + 86_400_000).toISOString(), line('happytohelp.outside_desk.read', { number: '7' }),
  line('happytohelp.outside_desk.draft', { id: 'a' })].join('\n') + '\n');
 await json('starter-wakes.json', running(nextWork(baseline, {}, null).next, Date.now() + 6 * 86_400_000));
 await json('starter.json', {
  folder: root, harness: fileURLToPath(new URL('..', import.meta.url)), node: process.execPath,
  rer: join(root, 'rer.mjs'), agent: { kind: 'claude', bin: join(root, 'claude') }, env: { HOME: root, PATH: process.env.PATH },
 });
 await writeFile(join(root, 'rer.mjs'), `
 const tool = process.argv[4], { seed } = JSON.parse(process.argv[6] ?? '{}');
 console.log(JSON.stringify(tool === 'app.access' ? { seed, installation_id: 'one', resource: 'https://' + seed + '.example/mcp', access_token: 'edge-token', expires_in: 86400 }
  : tool === 'read_handover' ? ${JSON.stringify(baseline)} : { apps: [{ app: 'happytohelp', address: 'https://1.1.1.1/' }] }));
 `);
 // The help desk at its door: each look is counted, and the call that writes may never come.
 await writeFile(join(root, 'door.mjs'), `
 import { appendFileSync, readFileSync } from 'node:fs';
 globalThis.fetch = async (url, init) => {
  if (new URL(url).pathname.startsWith('/.well-known')) return Response.json({ scopes_supported: ['events:read'] });
  if (!url.endsWith('/mcp')) return new Response('', { status: 404 });
  const { method, params } = JSON.parse(init.body), name = params.name?.split('happytohelp.')[1];
  if (method === 'tools/list') return Response.json({ result: { tools: ['outside.list', 'outside_desk.list', 'outside_desk.read', 'outside_desk.draft']
   .map(name => ({ name: 'happytohelp.' + name, annotations: { readOnlyHint: !name.endsWith('draft') } })) } });
  const desk = JSON.parse(readFileSync(${JSON.stringify(join(root, 'desk.json'))}, 'utf8'));
  appendFileSync(${JSON.stringify(join(root, 'looks'))}, name + '\\n');
  return Response.json({ result: { structuredContent: name === 'outside.list' ? { events: [], more: false } : name === 'outside_desk.read' ? desk.ticket : desk.list } });
 };
 `);
 await writeFile(join(root, 'claude'), '#!/bin/bash\n{ cat; echo; } >> prompts\n', { mode: 0o755 });
 const looks = async name => (await read('looks')).split('\n').filter(row => row === name).length;
 const until = async (what, check) => {
  for (const deadline = Date.now() + 25_000; !await check();) {
   if (Date.now() >= deadline) assert.fail(what);
   await delay(50, undefined, { signal: t.signal });
  }
 };
 const started = text => until(text, async () => (await read('prompts')).includes(text) && (await read(join('passes', '.lock-holder'))) === '');
 const waiting = question_stands => [{ id: 'ticket-a', question_stands, has_draft: true }];
 const desk = { list: { connected: true, rules: [{ id: 'r1', rule: 'Private words of the owner', from: 'owner' }], waiting: waiting(true) }, ticket: { state: 'answered' } };
 const change = async edit => { edit(desk); await json('desk.json', desk); };
 await change(() => {});
 starter = spawn(process.execPath, ['--import', join(root, 'door.mjs'), '--import', fileURLToPath(new URL('fixtures/fast-clock.mjs', import.meta.url)),
  fileURLToPath(new URL('main.mjs', import.meta.url)), join(root, 'starter.json')], { stdio: 'ignore', env: { ...process.env, FAST_CLOCK: '200' } });
 exited = new Promise(resolve => starter.once('close', resolve));

 await until('the first look', async () => await looks('outside_desk.list') && await looks('outside_desk.read'));
 // A rule the agent kept from a correction is its own work. One of the owner's is news.
 await change(({ list }) => list.rules.push({ id: 'r2', rule: 'Offer an exchange first', from: 'correction' }));
 const quiet = await looks('outside_desk.list');
 await until('a look after the correction', async () => await looks('outside_desk.list') > quiet + 1);
 assert.equal(await read('prompts'), '');
 await change(({ list }) => list.rules.push({ id: 'r3', rule: 'Never promise a date', from: 'owner' }));
 await started('What woke this session: The owner\'s rules for you in their help desk changed');
 const after = await looks('outside_desk.list');
 await until('a look after that session', async () => await looks('outside_desk.list') > after);
 // The team answered the question on a ticket that still waits: the short session reads that ticket.
 await change(({ list }) => { list.waiting = waiting(false); });
 await started('Customers wrote, or the team answered');
 await change(({ ticket }) => { ticket.note = 'Yes, it fits. Anil'; });
 await started('shows something new: look {"name":"happytohelp.outside_desk.read","arguments":{"number":"7"}}');
 const prompts = await read('prompts');
 assert.equal(prompts.match(/What woke this session|Customers wrote, or/g).length, 3);
 assert.equal(await looks('outside_desk.draft'), 0);
 assert.doesNotMatch(prompts + await read('starter-events.json'), /Private words|Never promise a date|it fits/);
});
