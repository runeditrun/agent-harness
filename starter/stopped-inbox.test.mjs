import assert from 'node:assert/strict';
import { once } from 'node:events';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { businessHttp } from './fixtures/business-http.mjs';
import { specialistStarter } from './fixtures/specialist-starter.mjs';

test('a pending specialist event stays unleased while stopped and is handled and acknowledged after Resume', { timeout: 60_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'stopped-inbox-'));
 const now = Date.now(), at = new Date(now).toISOString();
 const handover = { stopped: true, sessions: [], wake: [{ reason: 'new_work', at }], wanted: [], hand_off: [] };
 const event = { source: 'uptime', type: 'check_down', installationId: 'uptime-install', eventId: 'check-1',
  resourceId: 'monitor', occurredAt: at, leaseId: 'lease-1', leaseUntil: new Date(now + 300_000).toISOString() };
 const calls = [], acks = [];
 const business = await businessHttp(t, root, async (name, args) => {
  calls.push(name);
  if (name === 'read_handover') return handover;
  if (name === 'installations.list') return { apps: [] };
  if (name === 'specialist.events.pending') {
   assert.deepEqual(args, { limit: 1 });
   return { events: [event], retryAt: event.leaseUntil };
  }
  assert.equal(name, 'specialist.events.ack');
  acks.push(args);
  return { status: 'acknowledged', eventId: event.eventId };
 });
 const launch = await specialistStarter(root, business, handover, now);
 const acts = [{ tool: 'Lamp', resourceId: 'incident-1' }];
 await writeFile(join(root, 'uptime-result'), JSON.stringify({ acts }));
 const starter = launch(), exited = once(starter, 'close');
 t.after(async () => { starter.kill('SIGTERM'); await exited; await rm(root, { recursive: true, force: true }); });
 const until = async check => {
  while (!await check().catch(error => { if (error.code !== 'ENOENT') throw error; })) {
   assert.equal(starter.exitCode, null);
   await delay(25, undefined, { signal: t.signal });
  }
 };
 const handled = join(root, 'handled');
 await until(async () => calls.length >= 3);
 assert.deepEqual(new Set(calls), new Set(['read_handover']));
 await assert.rejects(readFile(handled), { code: 'ENOENT' });
 assert.deepEqual(acks, []);

 handover.stopped = false;
 await until(async () => (await readFile(handled, 'utf8')).includes(event.eventId));
 const dispatches = (await readFile(handled, 'utf8')).trim().split('\n').map(line => JSON.parse(line));
 assert.deepEqual(dispatches.map(({ eventId, seat }) => [eventId, seat]), [[event.eventId, 'status editor']]);
 const polls = () => calls.filter(name => name === 'read_handover').length;
 const afterStart = polls();
 await until(async () => polls() >= afterStart + 2);
 assert.deepEqual(acks, []);
 await writeFile(join(root, 'finish'), '');
 await until(async () => acks.length > 0);
 assert.equal(calls.filter(name => name === 'specialist.events.pending').length, 1);
 assert.deepEqual(acks, [{ installationId: event.installationId, eventId: event.eventId, leaseId: event.leaseId, acts }]);
});
