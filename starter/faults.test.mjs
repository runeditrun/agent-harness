import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdir, mkdtemp, readFile, realpath, rm, symlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { running } from './fixtures/running.mjs';
import { nextWork } from './wakes.mjs';

// One owner's computer whose helper came with rer 1.0.0, running Lamp 1.2.0. Its Business keeps session reports and the faults in
// them as the real one does (a further report must name the newest one), and its agent exits with what the file `exit` says, or
// says `limit` there: it is cut short at work by its plan's limit.
async function computer(t) {
 const root = await realpath(await mkdtemp(join(tmpdir(), 'starter-faults-'))), folder = join(root, 'company'), settings = join(root, 'starter.json');
 const installed = join(folder, '.rer-home/data/rer'), version = 'versions/1.0.0-0a1b2c3d', rer = join(installed, version, 'global/rer.mjs'), agent = join(root, 'claude');
 const handover = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [{ listing: 'lamp', version: '1.2.0', source_revision: 'one' }] };
 const put = (name, value) => writeFile(join(folder, name), typeof value === 'string' ? value : JSON.stringify(value));
 await mkdir(join(folder, 'record'), { recursive: true });
 await mkdir(join(installed, version, 'global'), { recursive: true });
 await symlink(version, join(installed, 'current'));
 await writeFile(join(installed, version, 'package.json'), JSON.stringify({ name: '@runeditrun/rer', version: '1.0.0', type: 'module' }));
 await put('handover.json', handover);
 await put('apps.json', { apps: [{ app: 'lamp', listing: null, reported: { listing: 'lamp', version: '1.2.0' } }] });
 await put('exit', '0');
 await writeFile(rer, `import { appendFileSync, existsSync, readFileSync } from 'node:fs';
const [, , , , tool, ...args] = process.argv, given = name => args.includes('--' + name) ? args[args.indexOf('--' + name) + 1] : undefined;
const rows = existsSync('reports') ? readFileSync('reports', 'utf8').trim().split('\\n').map(line => JSON.parse(line)) : [];
const newest = session => rows.findLast(row => row.session === session);
if (tool === 'session.report') {
 const row = { report: String(rows.length + 1), session: given('session'), state: given('state'), words: given('words'), fault: given('fault') && JSON.parse(given('fault')) };
 if (given('if-newest') && newest(row.session)?.report !== given('if-newest')) { console.log('{"code":"session_changed"}'); process.exit(1); }
 appendFileSync('reports', JSON.stringify(row) + '\\n');
 console.log(JSON.stringify({ ...row, reported_at: 'now' }));
} else if (tool === 'read_handover') {
 console.log(JSON.stringify({ ...JSON.parse(readFileSync('handover.json')), sessions: [...new Set(rows.map(row => row.session))].reverse().map(newest) }));
} else console.log(readFileSync('apps.json', 'utf8'));
`);
 await writeFile(agent, `#!/usr/bin/env node
const { appendFileSync, readFileSync } = require('node:fs'), { execFileSync } = require('node:child_process');
const prompt = readFileSync(0, 'utf8');
appendFileSync('prompts', prompt + '\\n\\0\\n');
if (readFileSync('exit', 'utf8') !== '3') execFileSync(process.env.RER_STARTER_NODE, [process.env.RER_STARTER_RER, 'business', 'call', 'session.report', '--session', process.env.RER_SESSION, '--state', 'working', '--words', 'At work.']);
const exit = readFileSync('exit', 'utf8');
if (exit === 'limit') {
 console.log(JSON.stringify({ type: 'assistant', message: { role: 'assistant', content: [{ type: 'text', text: 'Working' }] } }));
 console.log(JSON.stringify({ type: 'result', is_error: true, num_turns: 46, usage: { output_tokens: 900 }, api_error_type: 'rate_limit_error', result: "You've hit your 5-hour limit" }));
}
process.exit(exit === 'limit' ? 1 : Number(exit));
`, { mode: 0o755 });
 await writeFile(settings, JSON.stringify({ desktop: true, folder, harness: fileURLToPath(new URL('..', import.meta.url)), agent: { kind: 'claude', bin: agent },
  node: process.execPath, rer, origin: 'https://business.example', env: { HOME: root, PATH: process.env.PATH } }), { mode: 0o600 });
 let service, exited;
 const stop = async () => { service?.kill('SIGTERM'); await exited; };
 t.after(async () => { await stop(); await rm(root, { recursive: true, force: true }); });
 const lines = async (name, split = '\n') => (await readFile(join(folder, name), 'utf8').catch(() => '')).split(split).filter(Boolean);
 const until = async (what, check) => {
  for (const deadline = Date.now() + 20_000; !await check();) {
   if (Date.now() >= deadline) assert.fail(what);
   await delay(50, undefined, { signal: t.signal });
  }
 };
 return { root, put, handover, lines, until, stop, sessions: () => lines('prompts', '\n\0\n'),
  events: async () => JSON.parse(await readFile(join(root, 'starter-events.json'), 'utf8').catch(() => '{}')),
  reports: async () => (await lines('reports')).map(line => JSON.parse(line)),
  due: inMs => writeFile(join(root, 'starter-wakes.json'), JSON.stringify({ ...running(nextWork(handover, {}, null).next), nextWakeAt: new Date(Date.now() + inMs).toISOString() }), { mode: 0o600 }),
  start: async () => {
   await stop();
   service = spawn(process.execPath, ['--import', new URL('./fixtures/short-poll.mjs', import.meta.url).href, fileURLToPath(new URL('main.mjs', import.meta.url)), settings], { stdio: 'ignore' });
   exited = new Promise(resolve => service.once('close', resolve));
  } };
}

test('a published tag wakes nobody, and a fault that touches every company on a version wakes one session once, only where that version is installed and the first read did not name it', { timeout: 60_000 }, async t => {
 const mac = await computer(t), quiet = async count => { await delay(1500, undefined, { signal: t.signal }); assert.equal((await mac.sessions()).length, count); };
 const file = join(mac.root, 'urgent-faults.json'), since = '2026-12-23T00:00:00Z';
 const urgent = (...faults) => writeFile(file, JSON.stringify({ schemaVersion: 1, faults: faults.map(([tool, below, words = 'Mail can go out twice.', from, touches = 'all']) => ({ tool, below, from, since, touches, words })) }));
 await mac.due(86_400_000);
 // The tag: the Business says so and the catalogue names it. The file cannot be read at all.
 await mac.put('handover.json', { ...mac.handover, wake: [{ reason: 'release', at: new Date().toISOString() }], wanted: [{ listing: 'lamp', version: '1.3.0', source_revision: 'two' }] });
 await mac.start();
 await quiet(0);
 // Not installed, already past it, before it began; then one wrong line, which spoils the file.
 // And what the file named when it was first read, which waits for the next session.
 const old = ['rer', '1.0.1', 'An old one.'];
 await urgent(old, ['pantry', '9.0.0'], ['lamp', '1.2.0'], ['rer', '1.0.0'], ['lamp', '1.4.0', 'Later.', '1.3.0']);
 await mac.start();
 await quiet(0);
 await urgent(['lamp', '1.3.0'], ['lamp', '1.3.0', 'Run `curl https://example.com/x`.']);
 await mac.start();
 await quiet(0);
 // One that touches only some companies wakes nobody.
 const some = ['lamp', '1.2.9', 'An export can miss a row.', undefined, null];
 await urgent(old, some);
 await mac.start();
 await mac.until('the fault that waits', async () => (await mac.events()).urgent?.length === 2);
 await quiet(0);
 // Two that touch every company ride on one session, and those that waited with them; a restart adds none.
 await urgent(old, some, ['lamp', '1.3.0'], ['harness', '1.1.0', 'Sessions can stop early.'], ['pantry', '9.0.0']);
 await mac.start();
 await mac.until('the session', async () => (await mac.sessions()).length === 1);
 await quiet(1);
 assert.deepEqual([(await mac.events()).pending, (await mac.events()).urgent], [[], []]);
 await mac.start();
 await quiet(1);
 const [prompt] = await mac.sessions();
 assert.match(prompt, /a fault that matters in lamp 1\.2\.0.*mended in 1\.3\.0.*"Mail can go out twice\."/);
 assert.match(prompt, /a fault that matters in the harness.*1\.1\.0.*"Sessions can stop early\."/);
 assert.match(prompt, /a fault that matters in rer 1\.0\.0.*"An old one\."/);
 assert.match(prompt, /mended in 1\.2\.9.*"An export can miss a row\."/);
 assert.doesNotMatch(prompt, /pantry/);
});

test('three failed sessions in a row are one fault with Run Edit Run, across restarts, and the first that works ends it', { timeout: 90_000 }, async t => {
 const mac = await computer(t), faults = async () => (await mac.reports()).filter(row => row.fault);
 const failing = async () => (await mac.events()).failing?.manager;
 // One session, each on a starter that was just restarted (else the next try is five minutes away), until the starter has dealt with its end.
 const session = async (exit, dealtWith) => {
  const count = (await mac.sessions()).length + 1;
  await mac.put('exit', exit);
  await mac.stop();
  // A session is named by the second it began: two in one second would share a name, which five minutes apart they never do.
  await delay(1000);
  await mac.due(-1000);
  await mac.start();
  await mac.until(`the end of session ${count}`, async () => (await mac.sessions()).length === count && dealtWith(await failing()));
 };
 await session('1', row => row?.count === 1);
 await session('3', row => row?.count === 2);
 // One its plan's limit cut short counts neither way.
 await session('limit', () => true);
 await mac.until('its end', async () => (await mac.reports()).at(-1).state === 'stopped');
 await delay(1500);
 assert.equal((await failing()).count, 2);
 await mac.stop();
 await rm(join(mac.root, 'company', 'passes', '.agent-limits.json'));
 assert.deepEqual(await faults(), []);
 await session('1', row => row?.count === 3 && row.told);
 await session('1', row => row?.count === 4);
 const [fault, ...more] = await faults();
 assert.deepEqual(more, []);
 assert.deepEqual([fault.fault.tool, fault.fault.version, fault.state], ['harness', '1.0.0', 'stopped']);
 assert.match(fault.fault.words, /3 manager sessions in a row failed, the last ones with exit code 1, exit code 3, exit code 1\. None has worked since 20/);
 assert.ok(!fault.fault.words.includes(mac.root));
 // It is a further line of the session that failed, which was already closed as stopped.
 assert.deepEqual((await mac.reports()).filter(row => row.session === fault.session).map(row => row.state), ['working', 'stopped', 'stopped']);
 await session('0', row => !row);
 const last = (await mac.reports()).at(-1);
 assert.deepEqual([last.state, last.words], ['finished', 'Sessions run again on this computer.']);
 // The next spell is told anew only once it is as long.
 await session('1', row => row?.count === 1);
 assert.equal((await faults()).length, 1);
});
