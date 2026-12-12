import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { chmod, mkdir, mkdtemp, readFile, rm, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { catalogueRelease, nextWork } from './wakes.mjs';
import { publicAddress, watchTools } from './health.mjs';

test('a quiet catalogue keeps its original checkpoint and notices the first owner detail after restart', () => {
 const now = Date.now();
 const suggested = { listing: 'lamp', reason: 'Publish status', replaces: 'Old Page', replaces_from: 'proposal' };
 const plain = { listing: 'uptime' };
 const wanted = [suggested, plain];
 const initial = nextWork({ wanted }, {}, null, now);
 assert.deepEqual(initial.reasons, ['First connection']);
 const saved = JSON.stringify(initial.next);
 assert.deepEqual(Object.keys(initial.next), ['wake', 'access', 'releases', 'choices', 'health', 'closedDoors', 'dailyAt', 'paused']);
 for (const immediate of [false, true]) {
  const poll = (rows, cursor) => nextWork({ wanted: rows }, {}, JSON.parse(cursor), now + 1000, false, {}, immediate);
  const quiet = poll([plain, suggested], saved);
  assert.deepEqual(quiet.reasons, []);
  assert.equal(JSON.stringify(quiet.next), saved);
  for (const rows of [
   [{ ...suggested, replaces_from: 'owner' }, plain],
   [suggested, { ...plain, owner_workflow: 'Escalate outages' }],
  ]) {
   const changed = poll(rows, saved);
   assert.deepEqual(changed.reasons, ['The Business’s tool choices changed']);
   assert.equal(changed.next.choices, initial.next.choices);
   assert.doesNotMatch(JSON.stringify(changed), /Old Page|Escalate|Publish status/);
   const checkpoint = JSON.stringify(changed.next);
   assert.deepEqual(poll(rows, checkpoint).reasons, []);
   const cleared = poll(wanted, checkpoint);
   assert.deepEqual(cleared.reasons, changed.reasons);
   assert.equal(JSON.stringify(cleared.next), saved);
  }
 }
});

test('outside project, source and keep edits each wake once without disclosing the choice', () => {
 const now = Date.now();
 const original = { words: 'Uptime Kuma', reason: 'Monitor uptime', replaces: 'Old Watch' };
 const baseline = { wanted: [original] };
 // Existing installations have the purpose digest but no outside identities.
 const installed = nextWork(baseline, {}, null, now).next;
 delete installed.outsideChoices;
 const upgraded = nextWork(baseline, {}, installed, now + 1000);
 assert.deepEqual(upgraded.reasons, []);
 assert.equal(upgraded.next.dailyAt, now);
 const saved = JSON.parse(JSON.stringify(upgraded.next));
 const source = 'https://github.example/checks';
 const linked = { ...original, source_url: source };
 for (const [from, to] of [
  [original, { ...original, words: 'Gatus' }],
  [original, { keep: original.words, reason: original.reason, replaces: original.replaces }],
  [{ keep: 'Alpha' }, { keep: 'Beta' }], [linked, { ...linked, source_url: source + '-fork' }],
  [original, { ...original, replaces: 'Other Watch' }],
 ]) {
  const previous = from === original ? saved : nextWork({ wanted: [from] }, {}, null, now).next;
  const work = nextWork({ wanted: [to] }, {}, previous, now + 2000, false, {}, true);
  assert.equal(work.reasons.length, 1);
  assert.equal(work.next.releases, previous.releases);
  assert.ok(!work.reasons.includes(catalogueRelease));
  assert.doesNotMatch(JSON.stringify(work), /Kuma|Gatus|Watch|Alpha|Beta|github|Monitor uptime/);
  assert.deepEqual(nextWork({ wanted: [to] }, {}, work.next, now + 3000).reasons, []);
 }
 // A change detectable by the old digest still wakes on the first upgraded poll.
 assert.equal(nextWork({ wanted: [] }, {}, installed, now + 1000).reasons.length, 1);
});

test('choice identity ignores order, catalogue churn and report state but keeps each purpose with its tool', () => {
 const seed = { listing: 'lamp', version: 'before', source_revision: 'one', name: 'Lamp' };
 const check = { words: 'Gatus', reason: 'Monitor uptime' }, page = { words: 'Cachet', reason: 'Publish status' };
 const before = nextWork({ wanted: [seed, check, page] }, {}, null).next;
 const rolled = { ...seed, version: 'after', source_revision: 'two', name: 'Lamp Status', repository: 'changed',
  run_url: 'https://example.test/new', release_signature: { signature: 'new' }, selection_held: true };
 const current = { wanted: [page, rolled, check], sessions: [{ session: 'manager', words: 'Checked', state: 'finished' }] };
 assert.deepEqual(nextWork(current, {}, before).reasons, []);
 assert.deepEqual(nextWork(current, {}, before, Date.now(), false, {}, true).reasons, [catalogueRelease]);
 const swapped = [rolled, { ...check, reason: page.reason }, { ...page, reason: check.reason }];
 const work = nextWork({ wanted: swapped }, {}, before);
 assert.equal(work.reasons.length, 1);
 assert.ok(!work.reasons.includes(catalogueRelease));
 assert.equal(work.next.choices, before.choices);
 assert.notEqual(work.next.outsideChoices, before.outsideChoices);
 assert.deepEqual(nextWork({ wanted: swapped }, {}, work.next).reasons, []);
});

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
 const woke = nextWork(changed, { [tool]: false }, start.next, now + 30_000, false, {}, true);
 assert.deepEqual(woke.reasons, ['New work in the Business handover', 'A tool’s published release changed', 'Tool health changed at status.example']);
 const stored = JSON.parse(JSON.stringify(woke.next));
 assert.deepEqual(nextWork(changed, { [tool]: false }, stored, now + 60_000).reasons, []);
 assert.deepEqual(nextWork(changed, { [tool]: true }, stored, now + 60_000).reasons, ['Tool health changed at status.example']);
 assert.deepEqual(nextWork(changed, { [tool]: false }, { ...stored, paused: true }, now + 60_000).reasons, ['Business resumed']);
 assert.deepEqual(nextWork(changed, { [tool]: false }, stored, now + 86_400_000).reasons, ['Daily management pass']);
 assert.ok(nextWork(changed, {}, {}, now).reasons.includes('Daily management pass'));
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
 assert.match(await readFile(join(root, 'agent-stdin'), 'utf8'), /The Business starter woke this pass: First connection/);
 assert.doesNotMatch(args, /woke this pass|First connection/);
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

test('a company whose every agent connection is at its limit says so once in the Business, with the time it starts again', async t => {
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
 for (let i = 0; i < 200 && (await calls()).filter(([tool]) => tool === 'read_handover').length < 4; i++) await new Promise(r => setTimeout(r, 50));
 starter.kill('SIGTERM');
 assert.equal(await exited, 0);
 const reports = (await calls()).filter(([tool]) => tool === 'session.report').map(row => row.join(' '));
 assert.equal(reports.length, 1);
 assert.match(reports[0], /--state waiting/);
 assert.ok(reports[0].includes(new Date(reset * 1000).toISOString().slice(0, 10)));
});
