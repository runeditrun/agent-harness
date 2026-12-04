import assert from 'node:assert/strict';
import { test } from 'node:test';
import { nextWork } from './wakes.mjs';
import { publicAddress, watchTools } from './health.mjs';

test('due owner work, one health transition and a changed release each wake a pass once across restarts', () => {
 const now = Date.parse('2026-12-04T01:00:00Z');
 const at = new Date(now + 30_000).toISOString();
 const tool = 'https://status.example/';
 const handover = { wake: [{ reason: 'Owner decided', at }], hand_off: [],
  wanted: [{ listing: 'status', version: '1.0.0', source_revision: 'one' }] };
 const start = nextWork(handover, { [tool]: true }, null, now);
 assert.deepEqual(start.reasons, ['First connection']);
 assert.deepEqual(nextWork(handover, { [tool]: true }, start.next, now + 29_000).reasons, []);
 const changed = { ...handover, wanted: [{ listing: 'status', version: '1.1.0', source_revision: 'two' }] };
 const woke = nextWork(changed, { [tool]: false }, start.next, now + 30_000);
 assert.deepEqual(woke.reasons, ['New work in the Business handover', 'A tool’s published release changed', 'Tool health changed at status.example']);
 const stored = JSON.parse(JSON.stringify(woke.next));
 assert.deepEqual(nextWork(changed, { [tool]: false }, stored, now + 60_000).reasons, []);
 assert.deepEqual(nextWork(changed, { [tool]: true }, stored, now + 60_000).reasons, ['Tool health changed at status.example']);
 assert.deepEqual(nextWork(changed, { [tool]: false }, { ...stored, paused: true }, now + 60_000).reasons, ['Business resumed']);
 assert.deepEqual(nextWork(changed, { [tool]: false }, stored, now + 86_400_000).reasons, ['Daily management pass']);
});

test('the unattended health check only reads public HTTPS without credentials or query values', async () => {
 for (const address of ['127.0.0.1', '169.254.169.254', '100.100.100.200', '192.168.10.2', '::1', '::ffff:127.0.0.1', 'fc00::1']) {
  assert.equal(publicAddress(address), false, address);
 }
 for (const address of ['1.1.1.1', '2606:4700::1111']) assert.equal(publicAddress(address), true, address);
 const seen = [];
 const result = await watchTools([
  { address: 'https://127.0.0.1/' }, { address: 'https://[::ffff:127.0.0.1]/' },
  { address: 'http://status.example/' }, { address: 'https://status.example:1234/' },
  { address: 'https://user:pass@status.example/' }, { reported: { address: 'https://status.example/check?ignored=1#anchor' } },
 ], async url => { seen.push(url.href); return true; });
 assert.deepEqual(seen, ['https://status.example/check']);
 assert.deepEqual(result, { 'https://status.example/check': true });
});
