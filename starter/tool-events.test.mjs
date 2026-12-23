import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdir, mkdtemp, readFile, rm, rmdir, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { nextWork } from './wakes.mjs';
import { running } from './fixtures/running.mjs';


test('the starter wakes specialists for Oncall incidents and Spool issues once across a busy restart, beside a running manager pass, and the manager for an unpaired door, and tells it of a recovered incident', { timeout: 65_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'starter-tools-'));
 const lock = join(root, 'passes', '.lock'), specialistLock = join(root, 'passes', '.specialist-lock'), settings = join(root, 'starter.json');
 const prompts = join(root, 'prompts'), eventFile = join(root, 'starter-events.json');
 const baseline = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [] };
 // It all began three days ago, while the computer was shut; this company's starter has watched since before then.
 const at = Date.now() - 3 * 86_400_000;
 let starter, exited;
 t.after(async () => {
  starter?.kill('SIGTERM');
  await exited;
  await rm(root, { recursive: true, force: true });
 });
 const json = async (name, value) => writeFile(join(root, name), JSON.stringify(value), { mode: 0o600 });
 await mkdir(lock, { recursive: true });
 await mkdir(specialistLock);
 await json('starter-wakes.json', running(nextWork(baseline, {}, null).next));
 await json('starter-events.json', { seen: {}, pending: [], toolSince: at });
 await json('starter.json', {
  folder: root, harness: fileURLToPath(new URL('..', import.meta.url)), node: process.execPath,
  rer: join(root, 'rer.mjs'), agent: { kind: 'claude', bin: join(root, 'claude') },
  env: { HOME: root, PATH: process.env.PATH },
 });
 await writeFile(join(root, 'rer.mjs'), `
 const [, , , , tool, , args] = process.argv;
 if (tool === 'app.access') {
  const { seed, scopes } = JSON.parse(args);
  if (seed === 'uptime') {
   console.error('Business refused: This seed is not ready for agent access (seed_token_unavailable)');
   process.exit(1);
  }
  if (scopes.join() !== { oncall: 'incidents:read', 'errors-workbench': 'spool:evidence' }[seed]) process.exit(1);
  console.log(JSON.stringify({ seed, installation_id: seed + '-id', resource: 'https://' + seed + '.example/mcp', access_token: 'edge-token', expires_in: 86400 }));
 } else console.log(JSON.stringify(tool === 'read_handover' ? ${JSON.stringify(baseline)}
  : { apps: ['uptime', 'oncall', 'errors-workbench', 'mango'].map(app => ({ app, address: 'https://' + app + '.example/' })) }));
 `);
 await writeFile(join(root, 'paired-doors.mjs'), `
 globalThis.fetch = async (url, init) => {
  const { method, params: { name, arguments: args } } = JSON.parse(init.body);
  const door = { oncall: 'oncall', spool: 'errors-workbench' }[name.split('.')[0]];
  if (method !== 'tools/call' || url !== 'https://' + door + '.example/mcp' ||
      init.headers.Authorization !== 'Bearer edge-token' || init.redirect !== 'error') throw Error('wrong door');
  const iso = ${JSON.stringify(new Date(at).toISOString())};
  const incident = { id: 'incident-1', service: 'service-1', state: 'declared', createdAt: iso, title: 'private payload' };
  const result = {
   'oncall.alerts.list': { data: { alerts: [] } },
   'oncall.incidents.list': { data: [incident, { ...incident, id: 'incident-2', state: 'acknowledged', sourceRecovery: { at: iso } },
    { ...incident, id: 'done', state: 'resolved' }, { ...incident, id: 'historical', createdAt: '2020-01-01T00:00:00.000Z' }] },
   'spool.projects.list': { items: [{ id: 'web' }] },
   'spool.issues.list': args.project === 'web' && { items: [{ id: 'issue-1', state: 'open', first_seen: ${at}, title: 'private payload' },
    { id: 'issue-2', state: 'acknowledged', first_seen: ${at} }] },
  }[name];
  return Response.json({ result: { structuredContent: result } });
 };
 `);
 await writeFile(join(root, 'claude'), '#!/bin/bash\n{ cat; echo; } >> prompts\n', { mode: 0o755 });
 const until = async check => {
  while (!await check().catch(error => { if (error.code !== 'ENOENT') throw error; })) await delay(50, undefined, { signal: t.signal });
 };
 const events = async () => JSON.parse(await readFile(eventFile, 'utf8'));
 const start = () => {
  starter = spawn(process.execPath, ['--import', join(root, 'paired-doors.mjs'), '--import', fileURLToPath(new URL('fixtures/fast-clock.mjs', import.meta.url)), fileURLToPath(new URL('main.mjs', import.meta.url)), settings], { stdio: 'ignore' });
  exited = new Promise(resolve => starter.once('close', resolve));
 };
 start();
 await until(() => stat(join(root, 'passes', 'skipped.log')));
 assert.equal((await events()).pending.length, 2);
 const receipt = JSON.parse(await readFile(join(root, 'starter-watch.json'), 'utf8'));
 assert.equal(receipt.pid, starter.pid);
 for (const tool of ['oncall', 'spool']) {
  assert.ok(receipt.watches[tool].fulfilled >= 1 && Date.parse(receipt.watches[tool].fulfilled_at) >= Date.parse(receipt.started_at));
 }
 await assert.rejects(stat(prompts), { code: 'ENOENT' });
 starter.kill('SIGTERM');
 assert.equal(await exited, 0);
 // A manager pass still holds passes/.lock: the specialist starts beside it, and the manager's own wake waits for it.
 await rmdir(specialistLock);
 start();
 await until(async () => (await readFile(prompts, 'utf8')).includes('Tool events woke this session'));
 await until(async () => (await events()).pending.length === 0);
 await stat(lock);
 assert.doesNotMatch(await readFile(prompts, 'utf8'), /What woke this session/);
 await rmdir(lock);
 await until(async () => (await readFile(prompts, 'utf8')).includes('What woke this session'));
 const prompt = await readFile(prompts, 'utf8');
 assert.match(prompt, /"seat":"on-call responder","tool":"oncall","kind":"incident_opened","id":"incident-1","subject":"service-1"/);
 assert.match(prompt, /What woke this session.*oncall incident incident-2 has a source that recovered, and is open/s);
 assert.match(prompt, /"seat":"triage engineer","tool":"spool","kind":"issue_new","id":"issue-1","subject":"web"/);
 assert.doesNotMatch(prompt, /private payload|edge-token|historical|"done"|issue-2/);
 assert.equal(prompt.split('Tool events woke this session').length, 2);
 assert.match(prompt, /agent door is not paired, so its events wake nobody: uptime/);
});

test('the watch receipt says why a watch waits, without the refusal text', { timeout: 30_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'starter-watch-'));
 const json = async (name, value) => writeFile(join(root, name), JSON.stringify(value), { mode: 0o600 });
 const baseline = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [] };
 let starter, exited;
 t.after(async () => {
  starter?.kill('SIGTERM');
  await exited;
  await rm(root, { recursive: true, force: true });
 });
 await mkdir(join(root, 'passes', '.lock'), { recursive: true });
 await json('starter-wakes.json', running(nextWork(baseline, {}, null).next));
 await json('starter.json', {
  folder: root, harness: fileURLToPath(new URL('..', import.meta.url)), node: process.execPath,
  rer: join(root, 'rer.mjs'), agent: { kind: 'claude', bin: join(root, 'claude') }, env: { HOME: root, PATH: process.env.PATH },
 });
 // Uptime's access is refused by the Business; Oncall's door refuses the bearer.
 await writeFile(join(root, 'rer.mjs'), `
 const [, , , , tool, , args] = process.argv;
 if (tool === 'app.access') {
  const { seed } = JSON.parse(args);
  if (seed === 'uptime') { console.error(JSON.stringify({ code: 'seed_token_unavailable', message: 'private words' })); process.exit(1); }
  console.log(JSON.stringify({ seed, installation_id: seed + '-id', resource: 'https://' + seed + '.example/mcp', access_token: 'edge-token' }));
 } else console.log(JSON.stringify(tool === 'read_handover' ? ${JSON.stringify(baseline)}
  : { apps: ['uptime', 'oncall'].map(app => ({ app, address: 'https://' + app + '.example/' })) }));
 `);
 await writeFile(join(root, 'paired-doors.mjs'), 'globalThis.fetch = async () => new Response("private words", { status: 403 });\n');
 starter = spawn(process.execPath, ['--import', join(root, 'paired-doors.mjs'), fileURLToPath(new URL('main.mjs', import.meta.url)), join(root, 'starter.json')], { stdio: 'ignore' });
 exited = new Promise(resolve => starter.once('close', resolve));
 const file = join(root, 'starter-watch.json');
 while (!await stat(file).catch(() => null)) await delay(50, undefined, { signal: t.signal });
 const receipt = await readFile(file, 'utf8'), { pid, watches } = JSON.parse(receipt);
 assert.equal(pid, starter.pid);
 assert.deepEqual([watches.uptime.fulfilled, watches.uptime.reason], [0, 'access:seed_token_unavailable']);
 assert.deepEqual([watches.oncall.fulfilled, watches.oncall.reason], [0, 'oncall.alerts.list:http-403']);
 assert.doesNotMatch(receipt, /private words|edge-token/);
});

test('people who write to HappyToHelp and Pane wake the manager once, by ids alone, and what waited at the first read wakes nobody', { timeout: 60_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'starter-customers-')), prompts = join(root, 'prompts'), next = new Date(Date.now() + 3_600_000).toISOString();
 const json = async (name, value) => writeFile(join(root, name), JSON.stringify(value), { mode: 0o600 });
 const read = name => readFile(join(root, name), 'utf8').catch(() => '');
 const baseline = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [] };
 let starter, exited;
 const stop = async () => { starter?.kill('SIGTERM'); await exited; };
 t.after(async () => { await stop(); await rm(root, { recursive: true, force: true }); });
 await json('starter-wakes.json', { ...nextWork(baseline, {}, null).next, nextWakeAt: next });
 await json('starter.json', {
  folder: root, harness: fileURLToPath(new URL('..', import.meta.url)), node: process.execPath,
  rer: join(root, 'rer.mjs'), agent: { kind: 'claude', bin: join(root, 'claude') }, env: { HOME: root, PATH: process.env.PATH },
 });
 await writeFile(join(root, 'rer.mjs'), `
 const tool = process.argv[4];
 console.log(JSON.stringify(tool === 'app.access' ? { seed: JSON.parse(process.argv[6]).seed, installation_id: 'one', resource: 'https://tool.example/mcp', access_token: 'edge-token', expires_in: 86400 }
  : tool === 'read_handover' ? ${JSON.stringify(baseline)} : { apps: ['happytohelp', 'pane'].map(app => ({ app, address: 'https://127.0.0.1/' })) }));
 `);
 await writeFile(join(root, 'paired-doors.mjs'), `
 import { readFileSync } from 'node:fs';
 globalThis.fetch = async (url, init) => {
  const { params: { name, arguments: args } } = JSON.parse(init.body);
  const { tickets, held, inquiries } = JSON.parse(readFileSync(${JSON.stringify(join(root, 'queue.json'))}, 'utf8'));
  const answer = structuredContent => Response.json({ result: { structuredContent } });
  if (name === 'pane.inquiries.list') return answer({ next: null, total: inquiries.length, items: inquiries.map(([id, at, more]) => (
   { id, created_at: new Date(at).toISOString(), status: 'new', imported: null, answers: [], name: 'private payload', message: 'private payload', ...more })) });
  if (name === 'happytohelp.held_mail.list') return answer({ next_cursor: null, mail: held.map(([id, reason, received_at]) => ({ id, reason, received_at, subject: 'private payload' })) });
  if (name !== 'happytohelp.conversations.list' || args.needs_reply !== true) throw Error('wrong read');
  const conversations = tickets.map(([id, message, at]) => (
   { id, needs_reply_message_id: message, waiting_since: at, updated_at: at, subject: 'private payload', excerpt: 'private payload', requester: { email: 'private payload' } }));
  return answer({ conversations, next_cursor: null, ...held.length && { held_mail: { held: held.length } } });
 };
 `);
 await writeFile(join(root, 'claude'), '#!/bin/bash\n{ cat; echo; } >> prompts\n', { mode: 0o755 });
 // Each start reads the queue at once; its receipt is this process's own.
 const start = async () => {
  await stop();
  starter = spawn(process.execPath, ['--import', join(root, 'paired-doors.mjs'), '--import', fileURLToPath(new URL('fixtures/short-poll.mjs', import.meta.url)), fileURLToPath(new URL('main.mjs', import.meta.url)), join(root, 'starter.json')], { stdio: 'ignore' });
  exited = new Promise(resolve => starter.once('close', resolve));
  for (;;) {
   const { pid, watches } = JSON.parse(await read('starter-watch.json') || '{}');
   if (pid === starter.pid && watches.happytohelp.fulfilled && watches.pane.fulfilled) return;
   await delay(50, undefined, { signal: t.signal });
  }
 };
 const before = Date.now() - 4 * 60_000, after = Date.now() - 3 * 60_000;
 // This company watched its tickets before held mail was read too: held mail that lay there then wakes nobody either.
 await json('starter-events.json', { seen: {}, pending: [], customers: { since: before, seen: { 'message-1': before }, waiting: [] } });
 const waited = { tickets: [['ticket-1', 'message-1', before]], held: [['held-0', 'sender_unproven', before]], inquiries: [['inquiry-1', before]] };
 await json('queue.json', waited);
 await start();
 await json('queue.json', { tickets: [['ticket-2', 'message-2', after], ...waited.tickets], held: [...waited.held, ['held-1', 'sender_unproven', after], ['held-2', 'spam', after]],
  inquiries: [['inquiry-2', after], ['inquiry-3', after, { status: 'replied' }], ['inquiry-4', after, { imported: { from: 'WordPress' } }], ...waited.inquiries] });
 await start();
 for (;;) {
  const { customers, inquiries } = JSON.parse(await read('starter-events.json'));
  if (!customers.waiting.length && !inquiries.waiting.length && await read('prompts')) break;
  await delay(50, undefined, { signal: t.signal });
 }
 await start();
 await delay(1_000);
 await stop();
 const prompt = await read('prompts');
 assert.equal(prompt.split('What woke this session').length, 2);
 for (const waits of ['ticket ticket-2 message message-2', 'held mail held-1', 'inquiry inquiry-2']) assert.ok(prompt.includes(waits), waits);
 assert.doesNotMatch(prompt + await read('starter-events.json') + await read('starter-watch.json'), /private payload/);
 assert.doesNotMatch(prompt, /ticket-1|held-[02]|inquiry-[134]/);
 assert.equal(JSON.parse(await read('starter-wakes.json')).nextWakeAt, next);
});

test('a tool the owner has not added yet is asked once and wakes nobody, and is read as soon as they add it', { timeout: 60_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'starter-unadded-')), next = new Date(Date.now() + 3_600_000).toISOString();
 const json = async (name, value) => writeFile(join(root, name), JSON.stringify(value), { mode: 0o600 });
 const lines = async name => (await readFile(join(root, name), 'utf8').catch(() => '')).split('\n').filter(Boolean);
 const baseline = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [{ listing: 'pane', owner_chosen: false }] };
 let starter, exited;
 t.after(async () => { starter?.kill('SIGTERM'); await exited; await rm(root, { recursive: true, force: true }); });
 await json('starter-wakes.json', { ...nextWork(baseline, {}, null).next, nextWakeAt: next });
 await json('handover.json', baseline);
 await json('starter.json', {
  folder: root, harness: fileURLToPath(new URL('..', import.meta.url)), node: process.execPath,
  rer: join(root, 'rer.mjs'), agent: { kind: 'claude', bin: join(root, 'claude') }, env: { HOME: root, PATH: process.env.PATH },
 });
 // Pane is the manager's own suggestion; the other tool is in nobody's choice, so its row names no listing.
 await writeFile(join(root, 'rer.mjs'), `
 import { appendFileSync, readFileSync, writeFileSync } from 'node:fs';
 const tool = process.argv[4], handover = JSON.parse(readFileSync('handover.json', 'utf8'));
 if (tool === 'app.access') {
  const { seed } = JSON.parse(process.argv[6]);
  appendFileSync('asked', seed + '\\n');
  if (!handover.wanted[0].owner_chosen) { console.log(JSON.stringify({ code: 'seed_token_unavailable', message: 'words', reason: 'tool-not-chosen' })); process.exit(1); }
  console.log(JSON.stringify({ seed, installation_id: 'one', resource: 'https://tool.example/mcp', access_token: 'edge-token', expires_in: 86400 }));
 } else {
  if (tool === 'read_handover') appendFileSync('turns', 'one\\n');
  console.log(JSON.stringify(tool === 'read_handover' ? handover : { apps: [{ app: 'pane', listing: 'pane', address: 'https://127.0.0.1/' }, { app: 'other.example', listing: null, address: 'https://127.0.0.2/' }] }));
 }
 `);
 await writeFile(join(root, 'paired-doors.mjs'), `
 globalThis.fetch = async (url, init) => init.body
  ? Response.json({ result: { structuredContent: { next: null, total: 0, items: [] } } }) : Response.json({ scopes_supported: ['events:read'] });
 `);
 await writeFile(join(root, 'claude'), '#!/bin/bash\n{ cat; echo; } >> prompts\n', { mode: 0o755 });
 const until = async check => { while (!await check()) await delay(50, undefined, { signal: t.signal }); };
 starter = spawn(process.execPath, ['--import', join(root, 'paired-doors.mjs'), '--import', fileURLToPath(new URL('fixtures/short-poll.mjs', import.meta.url)), fileURLToPath(new URL('main.mjs', import.meta.url)), join(root, 'starter.json')], { stdio: 'ignore' });
 exited = new Promise(resolve => starter.once('close', resolve));
 await until(async () => (await lines('turns')).length >= 8);
 assert.deepEqual([(await lines('asked')).sort(), await lines('prompts')], [['pane', 'pane'], []]);
 await json('handover.json', { ...baseline, wanted: [{ listing: 'pane', owner_chosen: true }] });
 await until(async () => JSON.parse(await readFile(join(root, 'starter-watch.json'), 'utf8')).watches.pane.fulfilled);
 assert.deepEqual(await lines('prompts'), []);
});
