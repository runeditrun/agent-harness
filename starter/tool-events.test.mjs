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
 await json('tool-watch.json', Object.fromEntries(['uptime', 'oncall'].map(seed => [seed, {
  installation_id: `${seed}-id`, origin: `https://${seed}.example`, after: new Date(at - 1000).toISOString(),
 }])));
 await json('starter.json', {
  folder: root, harness: fileURLToPath(new URL('..', import.meta.url)), node: process.execPath,
  rer: join(root, 'rer.mjs'), agent: { kind: 'claude', bin: join(root, 'claude') },
  env: { HOME: root, PATH: process.env.PATH },
 });
 await writeFile(join(root, 'rer.mjs'), `
 const [, , , , tool, , args] = process.argv;
 if (tool === 'app.access') {
  const { seed, installation_id, scopes } = JSON.parse(args);
  if (scopes.join() !== { uptime: 'uptime:read', oncall: 'incidents:read' }[seed] || installation_id !== seed + '-id') process.exit(1);
  const resource = 'https://' + seed + '.example/mcp';
  // Uptime answers as Train 43 (the bearer); Oncall as Train 44 (broker metadata only).
  console.log(JSON.stringify(seed === 'uptime' ? { seed, installation_id, resource, access_token: 'edge-token' }
   : { status: 'broker_required', seed, installation_id, resource, scopes, consent_id: 'consent-1' }));
 } else if (process.argv.slice(3, 5).join() === 'app,mcp') {
  // The broker side: it alone holds the bearer and presents it to the door.
  if (process.argv.slice(5).join() !== '--app,oncall,--installation-id,oncall-id,--scope,incidents:read') process.exit(2);
  await import('./paired-doors.mjs');
  for await (const line of (await import('node:readline')).createInterface({ input: process.stdin })) {
   const { id, method, params } = JSON.parse(line);
   if (id === undefined) continue;
   const result = method === 'tools/call' ? (await (await fetch('https://oncall.example/mcp', { method: 'POST', redirect: 'error',
    headers: { Authorization: 'Bearer edge-token' }, body: JSON.stringify({ method, params }) })).json()).result : { protocolVersion: '2025-11-25' };
   console.log(JSON.stringify({ jsonrpc: '2.0', id, result }));
  }
 } else console.log(JSON.stringify(tool === 'read_handover' ? ${JSON.stringify(baseline)} : { apps: [] }));
 `);
 await writeFile(join(root, 'paired-doors.mjs'), `
 globalThis.fetch = async (url, init) => {
  const { method, params: { name, arguments: args } } = JSON.parse(init.body);
  if (method !== 'tools/call' || url !== 'https://' + name.split('.')[0] + '.example/mcp' ||
      init.headers.Authorization !== 'Bearer edge-token' || init.redirect !== 'error') throw Error('wrong door');
  const monitor = { id: 'monitor-1', enabled: true, current: { state: 'Failing' } };
  const incident = { id: 'monitor-1:slot:trigger', startedAt: ${at}, endedAt: null, trigger: { title: 'private payload' } };
  const alert = { id: 'alert-1', observations: [{ intent: 'trigger', acceptedAt: ${JSON.stringify(new Date(at).toISOString())} }] };
  const result = {
   'uptime.monitors.list': { items: [monitor] },
   'uptime.reports.read': { incidents: [incident, { ...incident, id: 'historical', startedAt: 0 }] },
   'oncall.alerts.list': { data: args.cursor ? { alerts: [alert] } : { alerts: [], nextCursor: 'page-2' } },
  }[name];
  return Response.json({ result: { structuredContent: result } });
 };
 `);
 await writeFile(join(root, 'claude'), '#!/bin/bash\nprintf "%s\\n" "$2" >> prompts\n', { mode: 0o755 });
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
 assert.equal((await events()).pending.length, 2);
 const receipt = JSON.parse(await readFile(join(root, 'starter-watch.json'), 'utf8'));
 assert.equal(receipt.pid, starter.pid);
 for (const seed of ['uptime', 'oncall']) {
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
 await json('tool-watch.json', Object.fromEntries(['uptime', 'oncall'].map(seed => [seed, {
  installation_id: `${seed}-id`, origin: `https://${seed}.example`, after: new Date().toISOString(),
 }])));
 await json('starter.json', {
  folder: root, harness: fileURLToPath(new URL('..', import.meta.url)), node: process.execPath,
  rer: join(root, 'rer.mjs'), agent: { kind: 'claude', bin: join(root, 'claude') }, env: { HOME: root, PATH: process.env.PATH },
 });
 // Uptime's access is refused by the Business; Oncall's broker is refused its private exchange.
 await writeFile(join(root, 'rer.mjs'), `
 const [, , , , tool, , args] = process.argv;
 if (tool === 'app.access') {
  const { seed, installation_id } = JSON.parse(args);
  if (seed === 'uptime') { console.error(JSON.stringify({ code: 'seed_token_unavailable', message: 'private words' })); process.exit(1); }
  console.log(JSON.stringify({ status: 'broker_required', seed, installation_id, resource: 'https://' + seed + '.example/mcp', consent_id: 'consent-1' }));
 } else if (process.argv[3] === 'app') {
  for await (const line of (await import('node:readline')).createInterface({ input: process.stdin })) {
   const { id } = JSON.parse(line);
   console.log(JSON.stringify({ jsonrpc: '2.0', id, error: { code: -32000, message: 'Business refused the private app exchange (HTTP 403). private words' } }));
  }
 } else console.log(JSON.stringify(tool === 'read_handover' ? ${JSON.stringify(baseline)} : { apps: [] }));
 `);
 await writeFile(join(root, 'paired-doors.mjs'), 'globalThis.fetch = async () => { throw Error("no door read without access"); };\n');
 starter = spawn(process.execPath, ['--import', join(root, 'paired-doors.mjs'), fileURLToPath(new URL('main.mjs', import.meta.url)), join(root, 'starter.json')], { stdio: 'ignore' });
 exited = new Promise(resolve => starter.once('close', resolve));
 const file = join(root, 'starter-watch.json');
 while (!await stat(file).catch(() => null)) await delay(50, undefined, { signal: t.signal });
 const receipt = await readFile(file, 'utf8'), { pid, watches } = JSON.parse(receipt);
 assert.equal(pid, starter.pid);
 assert.deepEqual([watches.uptime.fulfilled, watches.uptime.reason], [0, 'access:seed_token_unavailable']);
 assert.deepEqual([watches.oncall.fulfilled, watches.oncall.reason], [0, 'broker:http-403']);
 assert.doesNotMatch(receipt, /private words|edge-token/);
});
