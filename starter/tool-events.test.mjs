import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdir, mkdtemp, readFile, rm, rmdir, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { nextWork } from './wakes.mjs';

test('the starter routes paired outages and alerts to specialists once across a busy restart', { timeout: 65_000 }, async t => {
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
 const route = { source: 'intake:uptime', service: 'service-1', id: '0f0e0d0c-0b0a-4908-8706-050403020100' };
 await json('tool-watch.json', {
  ...Object.fromEntries(['uptime', 'oncall'].map(seed => [seed, {
   installation_id: `${seed}-id`, origin: `https://${seed}.example`, after: new Date(at - 1000).toISOString(),
  }])),
  oncall_drill: { installation_id: 'oncall-id', origin: 'https://oncall.example', after: new Date(at - 1000).toISOString(), route },
 });
 await json('starter.json', {
  folder: root, harness: fileURLToPath(new URL('..', import.meta.url)), node: process.execPath,
  rer: join(root, 'rer.mjs'), agent: { kind: 'claude', bin: join(root, 'claude') },
  env: { HOME: root, PATH: process.env.PATH },
 });
 await writeFile(join(root, 'rer.mjs'), `
 const [, , , , tool, , args] = process.argv;
 if (tool === 'app.access') {
  const { seed, installation_id, scopes } = JSON.parse(args);
  if (!{ uptime: ['uptime:read'], oncall: ['incidents:read', 'drills:read'] }[seed].includes(scopes.join()) || installation_id !== seed + '-id') process.exit(1);
  console.log(JSON.stringify({ seed, installation_id, resource: 'https://' + seed + '.example/mcp', access_token: 'edge-token-' + scopes.join() }));
 } else console.log(JSON.stringify(tool === 'read_handover' ? ${JSON.stringify(baseline)} : { apps: [] }));
 `);
 await writeFile(join(root, 'paired-doors.mjs'), `
 const scopes = { 'uptime.monitors.list': 'uptime:read', 'uptime.reports.read': 'uptime:read', 'oncall.alerts.list': 'incidents:read', 'oncall.drills.inspect': 'drills:read' };
 globalThis.fetch = async (url, init) => {
  const { method, params: { name, arguments: args } } = JSON.parse(init.body);
  if (method !== 'tools/call' || url !== 'https://' + name.split('.')[0] + '.example/mcp' ||
      init.headers.Authorization !== 'Bearer edge-token-' + scopes[name] || init.redirect !== 'error') throw Error('wrong door');
  const monitor = { id: 'monitor-1', enabled: true, current: { state: 'Failing' } };
  const incident = { id: 'monitor-1:slot:trigger', startedAt: ${at}, endedAt: null, trigger: { title: 'private payload' } };
  const alert = { id: 'alert-1', observations: [{ intent: 'trigger', acceptedAt: ${JSON.stringify(new Date(at).toISOString())} }] };
  const result = {
   'uptime.monitors.list': { items: [monitor] },
   'uptime.reports.read': { incidents: [incident, { ...incident, id: 'historical', startedAt: 0 }] },
   'oncall.alerts.list': { data: args.cursor ? { alerts: [alert] } : { alerts: [], nextCursor: 'page-2' } },
   // The isolated route's one suppressed alert, opened and recovered; it is never in the ordinary alert list.
   'oncall.drills.inspect': JSON.stringify(args) === ${JSON.stringify(JSON.stringify(route))} && { route: { id: args.id, key: args.id, enabled: true, paging: { queuedRuns: 0, deliveryRecords: 0 },
    alert: { id: 'drill-alert-1', suppressed: true, state: 'recovered', openedAt: ${JSON.stringify(new Date(at).toISOString())}, recoveredAt: ${JSON.stringify(new Date(at + 1).toISOString())} } } },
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
  starter = spawn(process.execPath, ['--import', join(root, 'paired-doors.mjs'), fileURLToPath(new URL('main.mjs', import.meta.url)), settings], { stdio: 'ignore' });
  exited = new Promise(resolve => starter.once('close', resolve));
 };
 start();
 await until(() => stat(join(root, 'passes', 'skipped.log')));
 assert.equal((await events()).pending.length, 4);
 const receipt = JSON.parse(await readFile(join(root, 'starter-watch.json'), 'utf8'));
 assert.equal(receipt.pid, starter.pid);
 for (const seed of ['uptime', 'oncall', 'oncall_drill']) {
  assert.ok(receipt.watches[seed].fulfilled >= 1 && Date.parse(receipt.watches[seed].fulfilled_at) >= Date.parse(receipt.started_at));
 }
 await assert.rejects(stat(prompts), { code: 'ENOENT' });
 starter.kill('SIGTERM');
 assert.equal(await exited, 0);
 await rmdir(lock);
 start();
 await until(async () => (await events()).pending.length === 0);
 const prompt = await readFile(prompts, 'utf8');
 assert.match(prompt, /"seat":"status editor","kind":"check_down","id":"monitor-1:slot:trigger"/);
 assert.match(prompt, /"seat":"on-call responder","kind":"alert_raised","id":"alert-1"/);
 for (const kind of ['drill_opened', 'drill_recovered']) {
  assert.equal(prompt.split(`"seat":"on-call responder","kind":"${kind}","id":"drill-alert-1","subject":"${route.id}"`).length, 2);
 }
 assert.doesNotMatch(prompt, /private payload|edge-token|historical/);
 assert.equal(prompt.split('Run one scheduled specialist pass').length, 2);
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
 await json('tool-watch.json', Object.fromEntries(['uptime', 'oncall', 'oncall_drill'].map(watch => [watch, {
  installation_id: `${watch.split('_')[0]}-id`, origin: `https://${watch.split('_')[0]}.example`, after: new Date().toISOString(),
  ...watch === 'oncall_drill' && { route: { source: 'intake:uptime', service: 'service-1', id: '0f0e0d0c-0b0a-4908-8706-050403020100' } },
 }])));
 await json('starter.json', {
  folder: root, harness: fileURLToPath(new URL('..', import.meta.url)), node: process.execPath,
  rer: join(root, 'rer.mjs'), agent: { kind: 'claude', bin: join(root, 'claude') }, env: { HOME: root, PATH: process.env.PATH },
 });
 // Uptime's access is refused by the Business; Oncall's door refuses the bearer; company policy holds the drill read for review.
 await writeFile(join(root, 'rer.mjs'), `
 const [, , , , tool, , args] = process.argv;
 if (tool === 'app.access') {
  const { seed, installation_id } = JSON.parse(args);
  if (seed === 'uptime') { console.error(JSON.stringify({ code: 'seed_token_unavailable', message: 'private words' })); process.exit(1); }
  console.log(JSON.stringify({ seed, installation_id, resource: 'https://' + seed + '.example/mcp', access_token: 'edge-token' }));
 } else console.log(JSON.stringify(tool === 'read_handover' ? ${JSON.stringify(baseline)} : { apps: [] }));
 `);
 await writeFile(join(root, 'paired-doors.mjs'), `globalThis.fetch = async (url, init) => JSON.parse(init.body).params.name === 'oncall.drills.inspect'
  ? Response.json({ result: { isError: true, content: [{ type: 'text', text: 'private words' }], _meta: { 'com.runeditrun/error': { code: 'approval_required' } } } })
  : new Response('private words', { status: 403 });\n`);
 starter = spawn(process.execPath, ['--import', join(root, 'paired-doors.mjs'), fileURLToPath(new URL('main.mjs', import.meta.url)), join(root, 'starter.json')], { stdio: 'ignore' });
 exited = new Promise(resolve => starter.once('close', resolve));
 const file = join(root, 'starter-watch.json');
 while (!await stat(file).catch(() => null)) await delay(50, undefined, { signal: t.signal });
 const receipt = await readFile(file, 'utf8'), { pid, watches } = JSON.parse(receipt);
 assert.equal(pid, starter.pid);
 assert.deepEqual([watches.uptime.fulfilled, watches.uptime.reason], [0, 'access:seed_token_unavailable']);
 assert.deepEqual([watches.oncall.fulfilled, watches.oncall.reason], [0, 'oncall.alerts.list:http-403']);
 assert.deepEqual([watches.oncall_drill.fulfilled, watches.oncall_drill.reason], [0, 'oncall.drills.inspect:approval_required']);
 assert.doesNotMatch(receipt, /private words|edge-token/);
});
