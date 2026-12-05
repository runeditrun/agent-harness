import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdir, mkdtemp, readFile, rm, rmdir, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { admission as supportAdmission } from './fixtures/native-draft-door.mjs';
import { nextWork } from './wakes.mjs';

test('paired watches keep legacy dispatch across a busy restart with only HappyToHelp selected', { timeout: 20_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'starter-tools-'));
 const lock = join(root, 'passes', '.lock'), settings = join(root, 'starter.json');
 const prompts = join(root, 'prompts'), eventFile = join(root, 'starter-events.json');
 const baseline = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [] };
 const at = Date.now() - 1_000;
 let starter, exited;
 t.after(async () => {
  starter?.kill('SIGTERM');
  await exited;
  await rm(root, { recursive: true, force: true });
 });
 const json = async (name, value) => writeFile(join(root, name), JSON.stringify(value), { mode: 0o600 });
 await mkdir(lock, { recursive: true });
 await json('starter-wakes.json', nextWork(baseline, {}, null).next);
 await json('tool-watch.json', Object.fromEntries(['uptime', 'oncall'].map(seed => [seed, {
  installation_id: `${seed}-id`, origin: `https://${seed}.example`, after: new Date(at - 1000).toISOString(),
 }])));
 const config = {
  folder: root, harness: fileURLToPath(new URL('..', import.meta.url)), node: process.execPath,
  rer: join(root, 'rer.mjs'), agent: { kind: 'claude', bin: join(root, 'claude') },
  env: { HOME: root, PATH: process.env.PATH },
 };
 await json('starter.json', config);
 await writeFile(join(root, 'rer.mjs'), `
 const [, , , , tool, , args] = process.argv;
 if (tool === 'app.access') {
  const { seed, installation_id, scopes } = JSON.parse(args);
  if (scopes.join() !== { uptime: 'uptime:read', oncall: 'incidents:read' }[seed] || installation_id !== seed + '-id') process.exit(1);
  console.log(JSON.stringify({ seed, installation_id, resource: 'https://' + seed + '.example/mcp', access_token: 'edge-token' }));
 } else console.log(JSON.stringify(tool === 'read_handover' ? ${JSON.stringify(baseline)} : { apps: [] }));
 `);
 await writeFile(join(root, 'paired-doors.mjs'), `
 import { existsSync } from 'node:fs';
 const withNewEvent = row => existsSync(new URL('more-events', import.meta.url)) ? [row, { ...row, id: row.id + '-new' }] : [row];
 globalThis.fetch = async (url, init) => {
  const { method, params: { name, arguments: args } } = JSON.parse(init.body);
  if (method !== 'tools/call' || url !== 'https://' + name.split('.')[0] + '.example/mcp' ||
      init.headers.Authorization !== 'Bearer edge-token' || init.redirect !== 'error') throw Error('wrong door');
  const monitor = { id: 'monitor-1', enabled: true, current: { state: 'Failing' } };
  const incident = { id: 'monitor-1:slot:trigger', startedAt: ${at}, endedAt: null, trigger: { title: 'private payload' } };
  const alert = { id: 'alert-1', observations: [{ intent: 'trigger', acceptedAt: ${JSON.stringify(new Date(at).toISOString())} }] };
  const result = {
   'uptime.monitors.list': { items: [monitor] },
   'uptime.reports.read': { incidents: [...withNewEvent(incident), { ...incident, id: 'historical', startedAt: 0 }] },
   'oncall.alerts.list': { data: args.cursor ? { alerts: withNewEvent(alert) } : { alerts: [], nextCursor: 'page-2' } },
  }[name];
  return Response.json({ result: { structuredContent: result } });
 };
 `);
 await writeFile(join(root, 'claude'), '#!/bin/bash\n{ cat; echo; } >> prompts\n', { mode: 0o755 });
 const until = async check => {
  while (!await check().catch(error => { if (error.code !== 'ENOENT') throw error; })) await delay(50, undefined, { signal: t.signal });
 };
 const events = async () => JSON.parse(await readFile(eventFile, 'utf8'));
 const watchReceipt = async () => JSON.parse(await readFile(join(root, 'starter-watch.json'), 'utf8'));
 const start = () => {
  starter = spawn(process.execPath, ['--import', new URL('fixtures/short-poll.mjs', import.meta.url).href,
   '--import', join(root, 'paired-doors.mjs'), fileURLToPath(new URL('main.mjs', import.meta.url)), settings], { stdio: 'ignore' });
  exited = new Promise(resolve => starter.once('close', resolve));
 };
 start();
 await until(() => stat(join(root, 'passes', 'skipped.log')));
 assert.equal((await events()).pending.length, 2);
 const receipt = await watchReceipt();
 assert.equal(receipt.pid, starter.pid);
 for (const seed of ['uptime', 'oncall']) {
  assert.ok(receipt.watches[seed].fulfilled >= 1 && Date.parse(receipt.watches[seed].fulfilled_at) >= Date.parse(receipt.started_at));
 }
 await assert.rejects(stat(prompts), { code: 'ENOENT' });
 starter.kill('SIGTERM');
 assert.equal(await exited, 0);
 await rmdir(lock);
 await json('starter.json', { ...config, specialists: { happytohelp: supportAdmission } });
 await writeFile(join(root, 'more-events'), '');
 start();
 await until(async () => (await events()).pending.length === 0);
 const resumed = await watchReceipt();
 assert.equal(resumed.pid, starter.pid);
 assert.ok(resumed.watches.uptime.fulfilled > 0 && resumed.watches.oncall.fulfilled > 0);
 const prompt = await readFile(prompts, 'utf8');
 assert.match(prompt, /"seat":"status editor","kind":"check_down","id":"monitor-1:slot:trigger"/);
 assert.match(prompt, /"seat":"on-call responder","kind":"alert_raised","id":"alert-1"/);
 assert.match(prompt, /"seat":"status editor","kind":"check_down","id":"monitor-1:slot:trigger-new"/);
 assert.match(prompt, /"seat":"on-call responder","kind":"alert_raised","id":"alert-1-new"/);
 assert.doesNotMatch(prompt, /private payload|edge-token|historical/);
 assert.equal(prompt.split('Run one scheduled specialist pass').length, 2);
 await assert.rejects(stat(join(root, 'passes/specialist-work')), { code: 'ENOENT' });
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
 await json('starter-wakes.json', nextWork(baseline, {}, null).next);
 await json('tool-watch.json', Object.fromEntries(['uptime', 'oncall'].map(seed => [seed, {
  installation_id: `${seed}-id`, origin: `https://${seed}.example`, after: new Date().toISOString(),
 }])));
 await json('starter.json', {
  folder: root, harness: fileURLToPath(new URL('..', import.meta.url)), node: process.execPath,
  rer: join(root, 'rer.mjs'), agent: { kind: 'claude', bin: join(root, 'claude') }, env: { HOME: root, PATH: process.env.PATH },
 });
 // Uptime's access is refused by the Business; Oncall's door refuses the bearer.
 await writeFile(join(root, 'rer.mjs'), `
 const [, , , , tool, , args] = process.argv;
 if (tool === 'app.access') {
  const { seed, installation_id } = JSON.parse(args);
  if (seed === 'uptime') { console.error(JSON.stringify({ code: 'seed_token_unavailable', message: 'private words' })); process.exit(1); }
  console.log(JSON.stringify({ seed, installation_id, resource: 'https://' + seed + '.example/mcp', access_token: 'edge-token' }));
 } else console.log(JSON.stringify(tool === 'read_handover' ? ${JSON.stringify(baseline)} : { apps: [] }));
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

test('the ordinary manager wakes HappyToHelp when its door opens and reconciles one lost draft receipt', { timeout: 200_000 }, async t => {
 const { readdir } = await import('node:fs/promises');
 const { draftCompany } = await import('./fixtures/draft-company.mjs');
 const { admission, privateText } = await import('./fixtures/native-draft-door.mjs');
 const { root, harness, lock, handover, business, door, json, start, stop, until, polls,
  attempts, work, signalSupport, rows, prompts, specialists, wakes } = await draftCompany(t);
 const unlocked = async () => !(await stat(lock).catch(error => { if (error.code !== 'ENOENT') throw error; }));

 start();
 await until('initial handovers', async () => polls('running') >= 2);
 assert.deepEqual(door.requests, []);
 assert.deepEqual(await prompts(), []);
 const unrelated = new Date(Date.now() - 10_000).toISOString();
 handover.wake.push({ reason: 'new_work', at: unrelated });
 await until('unrelated manager wake finished', async () => (await prompts()).some(row => row.prompt.includes(unrelated)) && await unlocked());
 assert.deepEqual(door.requests, []);
 assert.deepEqual(await rows(), []);
 door.mode = 'denied';
 const first = new Date(Date.now() - 2000).toISOString();
 await signalSupport(first);
 handover.wake.push({ reason: 'new_work', at: first });
 await until('native refusal', async () => attempts('denied').length > 0);
 const managers = (await prompts()).filter(row => row.prompt.includes(first));
 assert.equal(managers.length, 1);
 assert.equal(managers[0].locked, true);
 const items = await rows();
 assert.equal(items.length, 1);
 const [pending] = items;
 assert.equal(pending.at, first);
 assert.equal(pending.receipt, undefined);
 assert.deepEqual(await specialists(), []);

 business.mode = 'stopped';
 await until('Business Stop', async () => (await wakes()).paused);
 await stop();
 await mkdir(lock);
 door.mode = 'lost-response';
 const paused = polls('stopped'), before = door.requests.length;
 start();
 await until('paused after restart', async () => polls('stopped') >= paused + 2);
 assert.equal(door.requests.length, before);
 business.mode = 'resumed';
 await until('shared pass lock', () => stat(join(root, 'passes/skipped.log')));
 assert.equal(door.requests.length, before);
 assert.deepEqual(await specialists(), []);
 await rmdir(lock);
 await until('draft committed with no response', async () => attempts('lost-response').length === 1);
 await until('runner released lock', unlocked);
 assert.equal(door.writes, 1);
 assert.equal((await rows())[0].receipt, undefined);
 assert.deepEqual(await specialists(), []);
 await stop();

 // The timed transition uses the production handover and native retry intervals.
 door.mode = 'denied';
 start(false);
 await until('pending item rechecked after restart', async () => attempts('denied').length === 2);
 const opened = process.hrtime.bigint();
 door.mode = 'open';
 await until('specialist after native readmission', async () => (await specialists()).length === 1, 130_000);
 const [firstPrompt] = await specialists();
 const elapsed = Number(BigInt(firstPrompt.at) - opened) / 1e9;
 t.diagnostic(`HappyToHelp synthetic door opening to specialist provider stdin: ${elapsed.toFixed(2)} seconds, production polling, no new manager event.`);
 assert.deepEqual((await rows())[0].receipt, { persisted_draft_delta: 1, delivery_delta: 0 });
 assert.equal(door.writes, 1);
 assert.equal(new Set(door.attempts.map(a => a.key)).size, 1);
 await until('first pass and daily account completed', async () => (await rows())[0].finished && await unlocked());
 await stop();

 // Rediscovery of the first wake and a genuinely later wake with an occupied composer.
 const second = new Date().toISOString();
 await work('queue', 'happytohelp', first);
 await signalSupport(second);
 handover.wake.push({ reason: 'new_work', at: second });
 start();
 await until('occupied composer pass completed', async () => (await rows()).filter(row => row.finished).length === 2);
 const after = polls('resumed');
 await until('subsequent handovers', async () => polls('resumed') >= after + 2);
 const done = (await rows()).sort((a, b) => a.at.localeCompare(b.at));
 assert.deepEqual(done.map(row => [row.at, row.receipt]), [
  [first, { persisted_draft_delta: 1, delivery_delta: 0 }], [second, { persisted_draft_delta: 0, delivery_delta: 0 }],
 ]);
 assert.equal(door.writes, 1);
 assert.equal(door.receipts.size, 2);
 assert.deepEqual(JSON.parse((await work('totals', 'happytohelp')).stdout), { persisted_draft_delta: 1, delivery_delta: 0 });
 assert.deepEqual(door.requests, door.attempts.flatMap(() => [
  'GET /health', 'GET /.well-known/oauth-protected-resource/mcp', 'GET /api/delegation/v1/identity', 'POST /mcp',
 ]));
 assert.deepEqual(attempts('open').map(a => a.key), done.map(row => row.key));
 const brief = await readFile(join(harness, 'roles/specialists/happytohelp.md'), 'utf8');
 const support = await specialists();
 assert.equal(support.length, 2);
 for (const row of support) {
  assert.equal(row.locked, true);
  assert.ok(row.prompt.includes(brief.trimEnd()), 'HappyToHelp role reached provider stdin');
 }
 for (const seed of ['lamp', 'spool', 'oncall', 'uptime']) {
  const other = await readFile(join(harness, 'roles/specialists', seed + '.md'), 'utf8');
  for (const row of support) assert.ok(!row.prompt.includes(other.trimEnd()), 'only the matching role reaches the provider');
 }
 const ledger = join(root, 'passes/account');
 const accounts = (await readdir(ledger)).filter(name => /^\d{4}-\d\d-\d\d\.json$/.test(name));
 assert.ok(accounts.length > 0);
 const ledgers = await Promise.all(accounts.map(name => json(join('passes/account', name))));
 const outcomes = ledgers.flatMap(day => day.items).filter(item => item.kind === 'outcome');
 assert.deepEqual(outcomes.map(item => item.words).sort(), [
  'Prepared 0 support drafts with 0 deliveries.', 'Prepared 1 support drafts with 0 deliveries.',
 ]);
 const visible = JSON.stringify([await prompts(), ledgers]);
 for (const value of [privateText, admission.installationId, admission.accountId, admission.clientId, admission.principalId,
  door.decisionId, door.grant.grantId, door.grant.access_token, ...door.receipts.keys()]) {
  assert.ok(!visible.includes(value), 'native data stayed out of provider inputs and the daily account');
 }
 assert.deepEqual(door.errors, []);
});
