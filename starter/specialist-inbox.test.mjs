import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { copyFile, mkdir, mkdtemp, readFile, readdir, rename, rm, rmdir, stat, writeFile, chmod } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { businessHttp } from './fixtures/business-http.mjs';
import { nextWork } from './wakes.mjs';

const local = name => fileURLToPath(new URL(name, import.meta.url));
const iso = time => new Date(time).toISOString();
const leaseMs = 300_000;

test('Business leases dispatch locked specialists, carry verified acts and recover across expiry and restart', { timeout: 60_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'specialist-inbox-'));
 const lock = join(root, 'passes/.lock'), settings = join(root, 'starter.json'), agent = join(root, 'claude');
 const json = (name, value) => writeFile(join(root, name), JSON.stringify(value), { mode: 0o600 });
 const handled = async () => (await readFile(join(root, 'handled'), 'utf8')).trim().split('\n').map(row => JSON.parse(row));
 const results = async () => (await readdir(join(root, 'passes'))).filter(name => /^specialist-.*\.json$/.test(name));
 const until = async check => {
  while (!await check().catch(error => { if (error.code !== 'ENOENT') throw error; })) await delay(25, undefined, { signal: t.signal });
 };
 let now = Date.now(), reads = 0, blocked = false, resumeRead, resumeAck, replays = 0;
 const advance = async time => {
  await json('clock-next', time);
  await rename(join(root, 'clock-next'), join(root, 'clock'));
  now = time;
 };
 const handover = { stopped: false, sessions: [], wake: [], wanted: [], hand_off: [] };
 const event = source => ({ source, installationId: source + '-install', eventId: 'native-42', resourceId: source + '-42',
  type: source === 'uptime' ? 'uptime.check.failed' : 'oncall.alert.raised', occurredAt: iso(now), payload: { private: 'never forward this text' } });
 const pending = [], acks = [], leases = [];
 let row = event('uptime'), untilTime = 0;
 const business = await businessHttp(t, root, async (name, args) => {
  if (name === 'read_handover') {
   reads++;
   if (blocked) await new Promise(resolve => { resumeRead = resolve; });
   return handover;
  }
  if (name === 'installations.list') return { apps: [] };
  if (name === 'specialist.events.pending') {
   assert.deepEqual(args, { limit: 1 });
   pending.push(now);
   if (!row) return { events: [], retryAt: null };
   if (untilTime > now) return { events: [], retryAt: iso(untilTime) };
   untilTime = now + leaseMs;
   const lease = { ...row, leaseId: 'lease-' + (leases.length + 1), leaseUntil: iso(untilTime) };
   leases.push(lease);
   return { events: [lease], retryAt: lease.leaseUntil };
  }
  assert.equal(name, 'specialist.events.ack');
  const saved = acks.find(previous => previous.leaseId === args.leaseId);
  if (saved) {
   assert.deepEqual(args, saved);
   replays++;
   return { status: 'acknowledged', eventId: saved.eventId, acknowledgedAt: iso(untilTime - 1) };
  }
  assert.ok(now < untilTime);
  const { installationId, eventId, leaseId } = leases.at(-1);
  assert.deepEqual(args, { installationId, eventId, leaseId, acts: row.source === 'uptime' ? acts : [] });
  acks.push(args);
  row = null;
  if (acks.length === 2) await new Promise(resolve => { resumeAck = resolve; });
  return { status: 'acknowledged', eventId, acknowledgedAt: iso(now) };
 });
 let starter, exited;
 const start = () => {
  starter = spawn(process.execPath, ['--import', local('./fixtures/starter-clock.mjs'), local('./main.mjs'), settings],
   { cwd: root, env: business.env, stdio: 'ignore' });
  exited = new Promise(resolve => starter.once('close', resolve));
 };
 const stop = async () => { starter?.kill('SIGTERM'); assert.equal(await exited, 0); };
 t.after(async () => {
  starter?.kill('SIGTERM');
  resumeRead?.();
  resumeAck?.();
  await exited;
  await rm(root, { recursive: true, force: true });
 });
 const acts = [{ tool: 'Lamp', resourceId: 'draft-7', address: 'https://status.example/incidents/draft-7' }];
 await advance(now);
 await mkdir(lock, { recursive: true });
 await copyFile(local('./fixtures/specialist-agent.mjs'), agent);
 await chmod(agent, 0o700);
 await json('starter-wakes.json', nextWork(handover, {}, null, now).next);
 await json('starter.json', { folder: root, harness: local('..'), node: process.execPath,
  rer: local('../node_modules/@runeditrun/rer/global/rer.mjs'), agent: { kind: 'claude', bin: agent }, ...business });
 await json('uptime-result', { acts });
 start();
 await until(async () => reads >= 2);
 assert.deepEqual(pending, []);
 handover.wake = [{ reason: 'new_work', at: iso(now) }];
 await until(() => stat(join(root, 'passes/skipped.log')));
 assert.equal(leases.length, 1);
 await assert.rejects(handled(), { code: 'ENOENT' });
 assert.deepEqual(acks, []);
 await rmdir(lock);
 await until(async () => (await handled()).length === 1);
 const [first] = await handled();
 assert.deepEqual(first, { seat: 'status editor', installationId: row.installationId, eventId: row.eventId,
  source: row.source, type: row.type, occurredAt: row.occurredAt, resourceId: row.resourceId });
 // Freeze the next handover while the pass commits its acts, then stop before the first ack.
 blocked = true;
 await until(async () => Boolean(resumeRead));
 await json('finish', true);
 await until(async () => (await results()).length === 1);
 await stop();
 blocked = false;
 resumeRead();
 assert.deepEqual(acks, []);
 start();
 await until(async () => pending.length === 2);
 const before = reads;
 await advance(untilTime - 1);
 await until(async () => reads >= before + 3);
 assert.equal(pending.length, 2, 'the retained wake must not poll during the invisible lease');
 await advance(untilTime);
 await until(async () => acks.length === 1 && (await results()).length === 0);
 assert.equal(acks[0].leaseId, 'lease-2');
 assert.equal((await handled()).length, 1, 'redelivery reused the committed result');

 // Same native ID on another installation is separate work. An invalid act cannot complete it.
 row = event('oncall');
 untilTime = 0;
 handover.wake = [{ reason: 'new_work', at: iso(now) }];
 await json('oncall-result', { acts: [{ ...acts[0], address: 'https://example.org/?private=1' }] });
 await until(async () => (await handled()).length === 2 && !await stat(lock).catch(() => null));
 assert.equal((await handled())[1].seat, 'on-call responder');
 assert.equal(acks.length, 1);
 assert.equal((await results()).length, 0);
 await json('oncall-result', { acts: [] });
 await advance(untilTime);
 await until(async () => Boolean(resumeAck));
 // Business has accepted the ack, but the HTTP reply never reached the runner.
 await stop();
 resumeAck();
 await advance(untilTime + 1);
 start();
 await until(async () => replays === 1 && (await results()).length === 0);
 assert.equal(acks.length, 2);
 assert.equal(acks[1].leaseId, 'lease-4');
 assert.equal((await handled()).length, 3);
});
