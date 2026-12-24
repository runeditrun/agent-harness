import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { chmod, mkdir, mkdtemp, readFile, rm, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { chosenReason, firstReason, nextWork, unsetReason } from './wakes.mjs';
import { publicAddress, watchTools } from './health.mjs';

test('due owner work and a changed release each wake a session once across restarts, and the manager chooses when it runs next', () => {
 const now = Date.parse('2026-12-04T01:00:00Z'), iso = ms => new Date(ms).toISOString();
 const at = new Date(now + 30_000).toISOString();
 const handover = { wake: [{ reason: 'Owner decided', at }], hand_off: [],
  wanted: [{ listing: 'status', version: '1.0.0', source_revision: 'one' }] };
 const start = nextWork(handover, [], null, now);
 assert.deepEqual(start.reasons, ['First connection']);
 assert.deepEqual(nextWork(handover, [], { ...start.next, nextWakeAt: iso(now + 86_400_000) }, now + 29_000).reasons, []);
 const changed = { ...handover, wanted: [{ listing: 'status', version: '1.1.0', source_revision: 'two' }] };
 const woke = nextWork(changed, [], { ...start.next, nextWakeAt: iso(now + 86_400_000) }, now + 30_000, false, true);
 assert.deepEqual(woke.reasons, ['New work in the Business handover', 'A tool’s published release changed']);
 // A session ran and chose its next one for two hours on.
 const stored = { ...JSON.parse(JSON.stringify(woke.next)), nextWakeAt: iso(now + 7_200_000) };
 assert.deepEqual(nextWork(changed, [], stored, now + 60_000).reasons, []);
 assert.deepEqual(nextWork(changed, [], { ...stored, paused: true }, now + 60_000).reasons, ['Business resumed']);
 // A listed release that a session already finished or holds wakes nothing; one at another revision, a step back to an
 // earlier version and one nobody decided on do.
 const list = (version, source_revision) => ({ ...handover, wanted: [{ ...handover.wanted[0], repository: 'https://github.com/just-every/run-uptime', version, source_revision }] });
 const releaseWoke = (body, retry_at) => nextWork(body, [], stored, now + 60_000, false, true, retry_at === undefined ? {} : {
  'status:just-every/run-uptime:v1.2.0': { commit: 'three', retry_at }, 'status:just-every/run-uptime:v1.0.0': { commit: 'one', retry_at } }).reasons.length === 1;
 assert.deepEqual([
  releaseWoke(list('1.2.0', 'three'), null), releaseWoke(list('1.2.0', 'three'), '2026-12-31T00:00:00Z'),
  releaseWoke(list('1.2.0', 'three')), releaseWoke(list('1.2.0', 'four'), null), releaseWoke(list('1.0.0', 'one'), null),
 ], [false, false, true, true, true]);
 // The chosen time wakes it, and keeps waking it until a session succeeds and moves it.
 const due = nextWork(changed, [], stored, now + 7_200_000);
 assert.deepEqual(due.reasons, [chosenReason]);
 assert.equal(due.next.nextWakeAt, iso(now + 7_200_000));
 // A snapshot on this loop with no chosen time (a driver cleared it) is due at once.
 assert.deepEqual(nextWork(changed, [], { ...stored, nextWakeAt: undefined }, now + 60_000).reasons, [unsetReason]);
 // A snapshot from an earlier pack line has a session due at once.
 const turnover = nextWork(changed, [], { ...stored, loop: 'earlier', nextWakeAt: iso(now + 86_400_000), dailyAt: now }, now + 60_000);
 assert.deepEqual([turnover.reasons, turnover.next.nextWakeAt, turnover.next.dailyAt], [[firstReason], iso(now + 60_000), undefined]);
 // The owner's direction wakes it once.
 const directed = { ...changed, standing_direction: { words: 'Focus on revenue.', revision: 2 } };
 const told = nextWork(directed, [], stored, now + 60_000);
 assert.deepEqual(told.reasons, ['The owner’s standing direction changed: read standing_direction in read_handover and follow it from now']);
 assert.deepEqual(nextWork(directed, [], told.next, now + 90_000).reasons, []);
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

test('a woken manager pass runs the locked, guarded runner, reports nothing final, and service stop ends it', async t => {
 const root = await mkdtemp(join(tmpdir(), 'starter-'));
 t.after(() => rm(root, { recursive: true, force: true }));
 // Fakes only at the edges: the Business (rer) and the model CLI.
 await writeFile(join(root, 'rer.mjs'), `import { appendFileSync } from 'node:fs';
const [, , , , tool, ...args] = process.argv;
appendFileSync(${JSON.stringify(join(root, 'calls.jsonl'))}, JSON.stringify([tool, ...args]) + '\\n');
const answers = { read_handover: { stopped: false, sessions: [{ session: 'setup-one', state: 'finished' }], wake: [], hand_off: [], wanted: [] },
 'installations.list': { apps: [] } };
process.stdout.write(JSON.stringify(answers[tool] ?? { ok: true }));
`);
 const agent = join(root, 'bin', 'claude');
 await mkdir(join(root, 'bin'));
 await writeFile(agent, `#!/bin/bash\nprintf '%s\\n' "$@" > ${JSON.stringify(join(root, 'agent-args'))}\ncat > ${JSON.stringify(join(root, 'agent-stdin'))}\necho $$ > ${JSON.stringify(join(root, 'agent-pid'))}\nexec sleep 60\n`);
 await chmod(agent, 0o755);
 const folder = join(root, 'company');
 await mkdir(folder, { mode: 0o700 });
 const settings = join(root, 'starter.json');
 await writeFile(settings, JSON.stringify({ folder, harness: fileURLToPath(new URL('..', import.meta.url)), agent: { kind: 'claude', bin: agent },
  node: process.execPath, rer: join(root, 'rer.mjs'), origin: 'https://business.example', env: { HOME: root, PATH: process.env.PATH } }), { mode: 0o600 });
 const starter = spawn(process.execPath, [fileURLToPath(new URL('main.mjs', import.meta.url)), settings], { stdio: 'ignore' });
 const exited = new Promise(resolve => starter.once('close', resolve));
 t.after(() => starter.kill('SIGKILL'));
 const until = async check => { for (let i = 0; i < 200; i++) { if (await check().catch(() => false)) return; await new Promise(r => setTimeout(r, 50)); } throw Error('timed out'); };
 await until(() => readFile(join(root, 'agent-pid'), 'utf8').then(Boolean));
 const args = await readFile(join(root, 'agent-args'), 'utf8');
 // The prompt reaches the agent on stdin: argv is readable by every process of this user.
 assert.match(await readFile(join(root, 'agent-stdin'), 'utf8'), /What woke this session: First connection/);
 assert.doesNotMatch(args, /woke this|First connection/);
 assert.match(args, /pass-guard\.py/);
 assert.ok((await stat(join(folder, 'passes', '.lock'))).isDirectory());
 const pid = Number(await readFile(join(root, 'agent-pid'), 'utf8'));
 starter.kill('SIGTERM');
 assert.equal(await exited, 0);
 assert.throws(() => process.kill(pid, 0), { code: 'ESRCH' });
 await assert.rejects(stat(join(folder, 'passes', '.lock')), { code: 'ENOENT' });
 const calls = (await readFile(join(root, 'calls.jsonl'), 'utf8')).trim().split('\n').map(line => JSON.parse(line));
 assert.ok(calls.every(([tool, ...rest]) => tool !== 'session.report' || !/finished|stopped/.test(rest.join(' '))));
});

test('a setup whose every agent connection is at its limit says so once in the Business, with the time it starts again, and starts on whichever connection has room first', async t => {
 const root = await mkdtemp(join(tmpdir(), 'starter-limited-'));
 t.after(() => rm(root, { recursive: true, force: true }));
 await writeFile(join(root, 'rer.mjs'), `import { appendFileSync } from 'node:fs';
const [, , , , tool, ...args] = process.argv;
appendFileSync(${JSON.stringify(join(root, 'calls.jsonl'))}, JSON.stringify([tool, ...args]) + '\\n');
process.stdout.write(JSON.stringify(tool === 'read_handover' ? { stopped: false, sessions: [], wake: [], hand_off: [], wanted: [] } : { apps: [] }));
`);
 const folder = join(root, 'company');
 await mkdir(join(folder, 'passes'), { recursive: true, mode: 0o700 });
 const reset = Math.floor(Date.now() / 1000) + 86_400;
 await writeFile(join(folder, 'passes', '.agent-limits.json'), JSON.stringify({ 'claude:/homes/one': reset, 'codex:/homes/two': reset + 3600 }));
 const settings = join(root, 'starter.json');
 await writeFile(settings, JSON.stringify({ folder, harness: fileURLToPath(new URL('..', import.meta.url)),
  agent: [{ kind: 'claude', home: '/homes/one', model: 'one' }, { kind: 'codex', home: '/homes/two', model: 'two' }],
  node: process.execPath, rer: join(root, 'rer.mjs'), origin: 'https://business.example', env: { HOME: root, PATH: process.env.PATH } }), { mode: 0o600 });
 const starter = spawn(process.execPath, ['--import', new URL('./fixtures/short-poll.mjs', import.meta.url).href,
  fileURLToPath(new URL('main.mjs', import.meta.url)), settings], { stdio: 'ignore' });
 const exited = new Promise(resolve => starter.once('close', resolve));
 t.after(() => starter.kill('SIGKILL'));
 const calls = async () => (await readFile(join(root, 'calls.jsonl'), 'utf8').catch(() => '')).trim().split('\n').filter(Boolean).map(line => JSON.parse(line));
 const reported = async () => (await calls()).filter(([tool]) => tool === 'session.report').map(row => row.join(' '));
 for (let i = 0; i < 200 && (await calls()).filter(([tool]) => tool === 'read_handover').length < 4; i++) await new Promise(r => setTimeout(r, 50));
 const reports = await reported();
 assert.equal(reports.length, 1);
 assert.match(reports[0], /--state waiting/);
 assert.ok(reports[0].includes(new Date(reset * 1000).toISOString().slice(0, 10)));
 // Codex has room again before Claude does: setup starts there.
 await writeFile(join(folder, 'passes', '.agent-limits.json'), JSON.stringify({ 'claude:/homes/one': reset }));
 for (let i = 0; i < 200 && (await reported()).length < 2; i++) await new Promise(r => setTimeout(r, 50));
 starter.kill('SIGTERM');
 assert.equal(await exited, 0);
 assert.match((await reported())[1] ?? '', /--session setup-\S+ --state started/);
});
