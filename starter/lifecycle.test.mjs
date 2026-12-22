import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdtemp, readFile, rm, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { businessFixture, rer } from './fixtures/business.mjs';
import { harnessWatch } from './install.mjs';
import { nextWork } from './wakes.mjs';
import { running } from './fixtures/running.mjs';

test('a joined starter runs a specialist beside a manager pass, stops both whole, resumes queued work once, and sees Disconnect while paused', { timeout: 60_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'joined-starter-'));
 const write = (name, text) => writeFile(join(root, name), text, { mode: 0o600 });
 const read = name => readFile(join(root, name), 'utf8');
 const json = async name => JSON.parse(await read(name));
 const at = new Date().toISOString(), event = { reason: 'owner_answer', at };
 const specialist = { reason: 'tool_event', seat: 'status editor', kind: 'check_down', id: 'incident', subject: 'monitor', at };
 const handover = { wake: [event], sessions: [], wanted: [], hand_off: [] };
 const business = await businessFixture(t, root, handover);
 // A company already running on this loop, so the owner's answer wakes a watch.
 const now = Date.now();
 await write('starter-wakes.json', JSON.stringify(running(nextWork({ ...handover, wake: [] }, {}, null, now).next, now)));
 await write('starter-events.json', JSON.stringify({ seen: {}, pending: [specialist] }));
 // This company already ran on this pack, so nothing here is a new installation.
 await write('starter-install.json', JSON.stringify({ acknowledged: [(await harnessWatch(fileURLToPath(new URL('..', import.meta.url)))()).id] }));

 // Exercise run-pass.sh and its real lock. This company's pass workload runs a managed OS child before model startup.
 await write('pass.env', `printf '%s %s %s\\n' "$$" "$4" "$starter_wake" >> workers
if [ ! -f resume ]; then
 trap 'exit 0' TERM
 sh -c 'trap "" TERM; echo "$$" > "managed$1.pid"; exec sleep 90' sh "$4" &
 wait "$!"
fi
exit 0
`);
 const harness = fileURLToPath(new URL('..', import.meta.url));
 const env = { HOME: root, PATH: '/usr/bin:/bin', RER_BUSINESS_STATE_DIR: business.directory };
 const settings = join(root, 'starter.json'), locks = ['.lock', '.specialist-lock'].map(name => join(root, 'passes', name));
 await write('starter.json', JSON.stringify({ folder: root, harness, node: process.execPath, rer, env,
  agent: { kind: 'claude', bin: join(root, 'claude') }, origin: business.origin }));
 const service = spawn(process.execPath, ['--import', new URL('./fixtures/short-poll.mjs', import.meta.url).href,
  join(harness, 'starter', 'main.mjs'), settings], { env, stdio: ['ignore', 'pipe', 'pipe'] });
 let output = '';
 service.stdout.on('data', chunk => { output += chunk; });
 service.stderr.on('data', chunk => { output += chunk; });
 const exited = once(service, 'close');
 let managed = [];
 t.after(async () => {
  service.kill('SIGTERM');
  await exited;
  for (const pid of managed) {
   try { process.kill(pid, 'SIGKILL'); } catch (error) { if (error.code !== 'ESRCH') throw error; }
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
 // The tool event's specialist and the owner's answer start together, each under its own lock.
 const pidFiles = ['managed--beside.pid', 'managed--wake.pid'];
 for (const name of pidFiles) await until(() => read(name).then(text => Number(text) > 0));
 managed = await Promise.all(pidFiles.map(async name => Number(await read(name))));
 const first = (await workers()).sort(), leaders = first.map(line => Number(line.split(' ')[0]));
 assert.equal(first.length, 2);
 assert.ok(first.some(line => / --beside .*"id":"incident"/.test(line)));
 assert.ok(first.some(line => / --wake Business handover wake: .*owner_answer/.test(line)));
 for (const lock of locks) assert.ok((await stat(lock)).isDirectory());
 // The starter keeps checking while both run.
 const polled = polls('running');
 await until(async () => polls('running') >= polled + 2);

 business.mode = 'stopped';
 await until(async () => polls('stopped') >= 3);
 for (const pid of [...leaders, ...managed]) assert.throws(() => process.kill(pid, 0), { code: 'ESRCH' });
 const children = managed;
 managed = [];
 for (const lock of locks) await assert.rejects(stat(lock), { code: 'ENOENT' });
 assert.deepEqual((await workers()).sort(), first);
 assert.deepEqual((await json('starter-events.json')).pending, [specialist, event]);
 assert.equal((await json('starter-wakes.json')).paused, true);
 t.diagnostic(`Stop: starter ${service.pid}, runners ${leaders} and children ${children} gone, both locks released, ${polls('stopped')} paused handovers.`);

 await write('resume', '');
 business.mode = 'resumed';
 await until(async () => (await json('starter-events.json')).pending.length === 0);
 const afterWork = polls('resumed');
 await until(async () => polls('resumed') >= afterWork + 2);
 const runs = await workers(), again = runs.slice(2);
 assert.equal(runs.length, 4);
 assert.ok(again.some(line => / --beside .*"id":"incident"/.test(line)));
 assert.ok(again.some(line => / --wake Business resumed.*owner_answer/.test(line)));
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
 // Every check completed while a pass and a specialist ran beside it.
 assert.doesNotMatch(output, /could not complete a check/);
 assert.deepEqual(await workers(), runs);
 for (const line of runs) assert.throws(() => process.kill(Number(line.split(' ')[0]), 0), { code: 'ESRCH' });
 for (const lock of locks) await assert.rejects(stat(lock), { code: 'ENOENT' });
 t.diagnostic(`Disconnect: ${polls('stopped') - beforeStop} more paused handovers, MCP and device renewal returned 401, starter ${service.pid} exited 0.`);
});
