import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { chmod, copyFile, mkdtemp, readFile, rename, rm, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { businessFixture, rer } from './fixtures/business.mjs';
import { nextWork } from './wakes.mjs';

test('a joined starter stops its whole pass, resumes queued work once, and sees Disconnect while paused', { timeout: 60_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'joined-starter-'));
 const write = (name, text) => writeFile(join(root, name), text, { mode: 0o600 });
 const read = name => readFile(join(root, name), 'utf8');
 const json = async name => JSON.parse(await read(name));
 let now = Date.now(), leaseUntil = 0, leases = 0;
 const at = new Date(now).toISOString(), event = { reason: 'owner_answer', at };
 const specialist = { source: 'uptime', type: 'check_down', eventId: 'incident', installationId: 'status', resourceId: 'monitor', occurredAt: at };
 const handover = { wake: [{ reason: 'new_work', at }, event], sessions: [], wanted: [], hand_off: [] };
 const acks = [];
 const business = await businessFixture(t, root, handover, (name, args) => {
  if (name === 'specialist.events.pending') {
   assert.deepEqual(args, { limit: 1 });
   if (acks.length) return { events: [], retryAt: null };
   if (now < leaseUntil) return { events: [], retryAt: new Date(leaseUntil).toISOString() };
   leaseUntil = now + 300_000;
   const retryAt = new Date(leaseUntil).toISOString();
   return { events: [{ ...specialist, leaseId: 'lease-' + ++leases, leaseUntil: retryAt }], retryAt };
  }
  assert.equal(name, 'specialist.events.ack');
  acks.push(args);
  return { status: 'acknowledged', eventId: args.eventId };
 });
 await write('clock', String(now));
 await write('starter-wakes.json', JSON.stringify(nextWork(handover, {}, null).next));
 // The manager already consumed new_work, but its saved wake still checks the Business inbox on startup.
 await write('starter-events.json', JSON.stringify({ seen: { new_work: now }, pending: [] }));

 // Exercise run-pass.sh and its real lock. This company's pass workload runs a managed OS child before model startup.
 await write('pass.env', `printf '%s %s %s\\n' "$$" "$4" "$5" >> workers
if [ ! -f resume ]; then
 trap 'exit 0' TERM
 sh -c 'trap "" TERM; echo "$$" > managed.pid; exec sleep 90' &
 wait "$!"
fi
`);
 const harness = fileURLToPath(new URL('..', import.meta.url));
 await copyFile(new URL('./fixtures/specialist-agent.mjs', import.meta.url), join(root, 'claude'));
 await chmod(join(root, 'claude'), 0o700);
 await write('uptime-result', JSON.stringify({ acts: [] }));
 const env = { HOME: root, PATH: dirname(process.execPath) + ':/usr/bin:/bin', RER_BUSINESS_STATE_DIR: business.directory };
 const settings = join(root, 'starter.json'), lock = join(root, 'passes', '.lock');
 await write('starter.json', JSON.stringify({ folder: root, harness, node: process.execPath, rer, env,
  agent: { kind: 'claude', bin: join(root, 'claude') }, origin: business.origin }));
 const service = spawn(process.execPath, ['--import', new URL('./fixtures/starter-clock.mjs', import.meta.url).href,
  join(harness, 'starter', 'main.mjs'), settings], { cwd: root, env, stdio: ['ignore', 'pipe', 'pipe'] });
 let output = '';
 service.stdout.on('data', chunk => { output += chunk; });
 service.stderr.on('data', chunk => { output += chunk; });
 const exited = once(service, 'close');
 let managed;
 t.after(async () => {
  service.kill('SIGTERM');
  await exited;
  if (managed) {
   try { process.kill(managed, 'SIGKILL'); } catch (error) { if (error.code !== 'ESRCH') throw error; }
  }
  await rm(root, { recursive: true, force: true });
 });
 const until = async check => {
  while (!await check().catch(error => { if (error.code !== 'ENOENT') throw error; })) {
   assert.equal(service.exitCode, null, 'starter exited before the expected transition: ' + output);
   await delay(25, undefined, { signal: t.signal });
  }
 };
 const workers = async () => (await read('workers')).trim().split('\n');
 const polls = mode => business.calls.filter(row => row.mode === mode && row.tool === 'read_handover').length;
 await until(() => read('managed.pid').then(text => Number(text) > 0));
 managed = Number(await read('managed.pid'));
 const [first] = await workers(), leader = Number(first.split(' ')[0]);
 assert.match(first, / --specialist /);
 assert.ok((await stat(lock)).isDirectory());

 business.mode = 'stopped';
 await until(async () => polls('stopped') >= 3);
 for (const pid of [leader, managed]) assert.throws(() => process.kill(pid, 0), { code: 'ESRCH' });
 const childPid = managed;
 managed = undefined;
 await assert.rejects(stat(lock), { code: 'ENOENT' });
 assert.deepEqual(await workers(), [first]);
 assert.deepEqual((await json('starter-events.json')).pending, [event]);
 assert.equal(leases, 1);
 assert.deepEqual(acks, []);
 assert.equal((await json('starter-wakes.json')).paused, true);
 t.diagnostic(`Stop: starter ${service.pid}, runner ${leader} and child ${childPid} gone, lock released, ${polls('stopped')} paused handovers.`);

 await write('finish', '');
 await write('resume', '');
 business.mode = 'resumed';
 await until(async () => (await json('starter-events.json')).pending.length === 0);
 const afterWork = polls('resumed');
 await until(async () => polls('resumed') >= afterWork + 2);
 const beforeExpiry = await workers();
 assert.equal(beforeExpiry.length, 2);
 assert.match(beforeExpiry[1], / --wake Business resumed.*owner_answer/);
 assert.equal(leases, 1);
 assert.deepEqual(acks, []);
 await write('clock-next', String(leaseUntil));
 now = leaseUntil;
 await rename(join(root, 'clock-next'), join(root, 'clock'));
 await until(async () => acks.length > 0);
 assert.equal(leases, 2);
 assert.deepEqual(acks, [{ installationId: 'status', eventId: 'incident', leaseId: 'lease-2', acts: [] }]);
 const runs = await workers();
 assert.equal(runs.length, 3);
 assert.match(runs[2], / --specialist .*"eventId":"incident"/);
 assert.equal((await json('starter-wakes.json')).paused, false);
 t.diagnostic(`Resume: starter ${service.pid}, one completed specialist retry and one manager pass, ${polls('resumed')} handovers.`);

 const beforeStop = polls('stopped');
 business.mode = 'stopped';
 await until(async () => polls('stopped') >= beforeStop + 2);
 assert.ok(business.calls.filter(row => row.mode === 'stopped').every(row => row.tool === 'read_handover'));
 business.mode = 'disconnected';
 assert.deepEqual(await exited, [0, null]);
 assert.deepEqual(business.refusals, ['/api/business/mcp', '/api/business/executors/token']);
 assert.match(output, /Business disconnected this computer/);
 assert.deepEqual(await workers(), runs);
 for (const line of runs) assert.throws(() => process.kill(Number(line.split(' ')[0]), 0), { code: 'ESRCH' });
 await assert.rejects(stat(lock), { code: 'ENOENT' });
 t.diagnostic(`Disconnect: ${polls('stopped') - beforeStop} more paused handovers, MCP and device renewal returned 401, starter ${service.pid} exited 0.`);
});
