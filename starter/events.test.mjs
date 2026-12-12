import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdir, mkdtemp, readFile, rename, rm, rmdir, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { nextWork } from './wakes.mjs';

const manager = String.raw`#!/usr/bin/env node
const fs = require('node:fs');
const prompt = fs.readFileSync(0, 'utf8');
fs.appendFileSync('prompts', prompt + '\n');
fs.writeFileSync(prompt.match(/passes\/[\w-]+\.plan\.json/)[0], '[]');
`;

async function until(check, signal) {
 for (;;) {
  if (await check().catch(error => {
   if (error.code === 'ENOENT') return false;
   throw error;
  })) return;
  await delay(50, undefined, { signal });
 }
}

async function launcher(rer, version) {
 const global = dirname(rer);
 await mkdir(join(global, 'update'), { recursive: true });
 await writeFile(join(global, 'update', 'latest.mjs'), 'console.log("1.2.3");\n');
 await writeFile(join(global, '..', 'package.json'), JSON.stringify({ version }));
}
const rerPath = folder => join(folder, 'sandbox/rer/node_modules/@runeditrun/rer/global/rer.mjs');
const versionCommand = `if (process.argv[2] === '--version') {
 console.log(JSON.parse(readFileSync(new URL('../package.json', import.meta.url))).version);
 process.exit(0);
}`;

test('the starter queues owner answers behind the pass lock and runs one pass for all of them', { timeout: 85_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'starter-wake-'));
 const folder = join(root, 'company'), bin = join(root, 'bin');
 const settings = join(root, 'starter.json'), rer = join(root, 'rer.mjs'), agent = join(bin, 'claude');
 const calls = join(folder, 'calls'), prompts = join(folder, 'prompts'), handoverPath = join(folder, 'handover.json');
 const lock = join(folder, 'passes', '.lock'), eventFile = join(root, 'starter-events.json');
 let service, exited;
 t.after(async () => {
  service?.kill('SIGTERM');
  await exited;
  await rm(root, { recursive: true, force: true });
 });
 await mkdir(lock, { recursive: true });
 await mkdir(bin);
 const event = { reason: 'owner_answer', at: new Date().toISOString() };
 const baseline = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [] };
 await writeFile(handoverPath, JSON.stringify({ ...baseline, wake: [event] }));
 await writeFile(join(root, 'starter-wakes.json'), JSON.stringify(nextWork(baseline, {}, null).next));
 await writeFile(rer, `import { appendFileSync, readFileSync } from 'node:fs';
const [, , area, command, tool, ...args] = process.argv;
if (area !== 'business' || command !== 'call' || args.join() !== '--json') process.exit(1);
appendFileSync('calls', tool + '\\n');
process.stdout.write(tool === 'read_handover' ? readFileSync('handover.json') : '{"apps":[]}');
`);
 await writeFile(agent, manager, { mode: 0o755 });
 await writeFile(settings, JSON.stringify({
  folder, harness: fileURLToPath(new URL('..', import.meta.url)), agent: { kind: 'claude', bin: agent },
  node: process.execPath, rer, origin: 'https://business.example', env: { HOME: root, PATH: process.env.PATH },
 }), { mode: 0o600 });
 const start = () => {
  service = spawn(process.execPath, ['--import', new URL('./fixtures/short-poll.mjs', import.meta.url).href,
   fileURLToPath(new URL('main.mjs', import.meta.url)), settings], { stdio: 'ignore' });
  exited = new Promise(resolve => service.once('close', resolve));
 };

 start();
 await until(() => stat(join(folder, 'passes', 'skipped.log')), t.signal);
 // A second answer while the lock is held queues a second wake; the one pass that reads the handover covers both.
 const later = { reason: 'owner_answer', at: new Date().toISOString() };
 await writeFile(handoverPath, JSON.stringify({ ...baseline, wake: [later] }));
 await until(async () => JSON.parse(await readFile(eventFile, 'utf8')).pending.length === 2, t.signal);
 await assert.rejects(stat(prompts), { code: 'ENOENT' });
 await rmdir(lock);
 await until(async () => !JSON.parse(await readFile(eventFile, 'utf8')).pending.length, t.signal);
 service.kill('SIGTERM');
 assert.equal(await exited, 0);
 const input = await readFile(prompts, 'utf8');
 assert.equal(input.split('Run one scheduled manager pass').length - 1, 1);
 for (const wake of [event, later]) assert.equal(input.split(`Business handover wake: ${JSON.stringify(wake)}`).length - 1, 1);
 assert.ok((await readFile(calls, 'utf8')).split('\n').filter(tool => tool === 'read_handover').length >= 3);

 // The same retained wake is still present after the service restarts and sees Stop.
 await writeFile(handoverPath, JSON.stringify({ ...baseline, stopped: true, wake: [later] }));
 start();
 await until(async () => JSON.parse(await readFile(join(root, 'starter-wakes.json'), 'utf8')).paused, t.signal);
 service.kill('SIGTERM');
 assert.equal(await exited, 0);
 assert.equal(await readFile(prompts, 'utf8'), input);
 assert.deepEqual(new Set((await readFile(calls, 'utf8')).trim().split('\n')), new Set(['read_handover', 'installations.list']));
});

test('the starter runs an owner request and nearby independent wakes once across polls and a restart', { timeout: 30_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'starter-request-'));
 const folder = join(root, 'company'), bin = join(root, 'bin');
 const settings = join(root, 'starter.json'), rer = join(root, 'rer.mjs'), agent = join(bin, 'claude');
 const prompts = join(folder, 'prompts'), handoverPath = join(folder, 'handover.json'), eventFile = join(root, 'starter-events.json');
 const lock = join(folder, 'passes', '.lock');
 let service, exited;
 t.after(async () => {
  service?.kill('SIGTERM');
  await exited;
  await rm(root, { recursive: true, force: true });
 });
 await mkdir(bin, { recursive: true });
 await mkdir(lock, { recursive: true });
 const at = new Date(Date.now() - 4_000).toISOString();
 const mine = { id: '0d8f6c1e-3a52-4c7e-9b1a-2f4e5d6c7b8a', words: 'Set our time zone.', asked_at: at, state: 'open', taken_by_this_computer: false };
 const theirs = { id: '7b1c2d3e-4f50-4a6b-8c7d-9e0f1a2b3c4d', words: 'Theirs.', asked_at: at, state: 'working', taken_by_this_computer: false };
 const baseline = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [] };
 const later = ms => new Date(Date.parse(at) + ms).toISOString();
 const work = at => ({ reason: 'new_work', at });
 const request = ({ id, asked_at }) => ({ reason: 'owner_request', id, at: asked_at });
 const first = work(later(2_000)), second = work(later(3_000));
 const followUp = { ...mine, id: 'a8db0b1e-64de-47cd-ada1-f041df92b6cc', asked_at: later(3_001) };
 const queuedLegacy = work(later(-1000)), bridge = work(later(-500));
 const asked = {
  ...baseline, wake: [work(at)], requests: [mine, theirs],
  independent_new_work_at: null, legacy_new_work_at: bridge.at,
 };
 const handover = body => writeFile(handoverPath, JSON.stringify(body));
 await handover(asked);
 // A legacy event is already queued when the offline starter first sees the upgrade and its unread bridge.
 await writeFile(eventFile, JSON.stringify({ seen: { new_work: Date.parse(queuedLegacy.at) }, pending: [queuedLegacy] }));
 await writeFile(join(root, 'starter-wakes.json'), JSON.stringify(nextWork(baseline, {}, null).next));
 await writeFile(rer, `import { readFileSync } from 'node:fs';
const [, , area, command, tool, ...args] = process.argv;
if (area !== 'business' || command !== 'call' || args.join() !== '--json') process.exit(1);
process.stdout.write(tool === 'read_handover' ? readFileSync('handover.json') : '{"apps":[]}');
`);
 await writeFile(agent, manager, { mode: 0o755 });
 await writeFile(settings, JSON.stringify({
  folder, harness: fileURLToPath(new URL('..', import.meta.url)), agent: { kind: 'claude', bin: agent },
  node: process.execPath, rer, origin: 'https://business.example', env: { HOME: root, PATH: process.env.PATH },
 }), { mode: 0o600 });
 const start = () => {
  service = spawn(process.execPath, ['--import', new URL('./fixtures/short-poll.mjs', import.meta.url).href,
   fileURLToPath(new URL('main.mjs', import.meta.url)), settings], { stdio: 'ignore' });
  exited = new Promise(resolve => service.once('close', resolve));
 };
 const queue = async () => JSON.parse(await readFile(eventFile, 'utf8'));
 const passInput = () => readFile(prompts, 'utf8');

 start();
 await until(async () => Object.hasOwn((await queue()).requests ?? {}, mine.id), t.signal);
 assert.deepEqual((await queue()).pending, [queuedLegacy, bridge, request(mine)]);

 // Ask then independent work, followed by the opposite order on a separate poll.
 await handover({ ...asked, wake: [first], independent_new_work_at: first.at });
 await until(async () => (await queue()).pending.some(row => row.at === first.at), t.signal);
 assert.deepEqual((await queue()).pending, [queuedLegacy, bridge, request(mine), first]);
 const both = { ...asked, wake: [work(followUp.asked_at)], requests: [mine, theirs, followUp], independent_new_work_at: second.at };
 await handover(both);
 await until(async () => Object.hasOwn((await queue()).requests, followUp.id), t.signal);
 assert.deepEqual((await queue()).pending, [queuedLegacy, bridge, request(mine), first, second, request(followUp)]);

 // Both signals and the request survive a restart before the pass lock becomes free.
 service.kill('SIGTERM');
 assert.equal(await exited, 0);
 await rmdir(lock);
 start();
 await until(async () => !(await queue()).pending.length, t.signal);
 const input = await passInput();
 // One pass per request; the four queued handover wakes ride on the first pass and are each named once.
 assert.equal(input.split('Run one scheduled manager pass').length - 1, 3);
 for (const { id } of [mine, followUp]) assert.equal(input.split(`request ${id}`).length - 1, 1);
 for (const wake of [queuedLegacy, bridge, first, second]) assert.equal(input.split(`Business handover wake: ${JSON.stringify(wake)}`).length - 1, 1);
 assert.ok(!input.includes(theirs.id) && !input.includes(mine.words) && !input.includes('New work in the Business handover'));
 assert.deepEqual(Object.keys((await queue()).requests), [mine.id, followUp.id]);

 // An older handover still schedules its ambiguous generic wake, even beside a nearby open request.
 const oldWake = work(later(3_700));
 await handover({ ...baseline, wake: [oldWake], requests: [mine, theirs, followUp] });
 await until(async () => (await passInput()).includes(JSON.stringify(oldWake)) && !(await queue()).pending.length, t.signal);
 const oldInput = await passInput();
 assert.equal(oldInput.split('Run one scheduled manager pass').length - 1, 4);
 assert.ok(oldInput.startsWith(input));

 // Returning to the new producer keeps both checkpoints. Closed requests are forgotten.
 await handover({ ...both, wake: [oldWake], requests: [theirs], legacy_new_work_at: oldWake.at });
 await until(async () => !Object.keys((await queue()).requests).length, t.signal);
 service.kill('SIGTERM');
 assert.equal(await exited, 0);
 assert.equal(await passInput(), oldInput);
});

test('a publisher answer to a held release queues one pass, once across repeats and a restart', { timeout: 30_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'starter-answer-'));
 const folder = join(root, 'company'), bin = join(root, 'bin');
 const settings = join(root, 'starter.json'), rer = rerPath(folder), agent = join(bin, 'claude');
 const calls = join(folder, 'calls'), prompts = join(folder, 'prompts'), jobs = join(folder, 'operations', 'manager-jobs.md');
 const lock = join(folder, 'passes', '.lock'), eventFile = join(root, 'starter-events.json');
 let service, exited;
 t.after(async () => {
  service?.kill('SIGTERM');
  await exited;
  await rm(root, { recursive: true, force: true });
 });
 await mkdir(bin, { recursive: true });
 await mkdir(lock, { recursive: true });
 await mkdir(join(folder, 'operations'));
 const release = 'lamp:example/run-lamp:v1.2.3', revision = 'a'.repeat(40), retry_at = '2099-01-01T00:00:00Z';
 await writeFile(join(folder, 'passes', 'release-dispositions.json'), JSON.stringify({
  [release]: { commit: revision, retry_at }, 'lamp:example/run-lamp:v1.2.2': { commit: 'b'.repeat(40), retry_at: null },
 }));
 const line = values => '<!-- release-answer ' + JSON.stringify({ release, revision, prerequisite: 'existing-install', receipt: 'work/a.md', ...values }) + ' -->\n';
 // An answer to a finished release and one naming another revision wake nothing.
 await writeFile(jobs, '# Manager jobs\n' + line({ release: 'lamp:example/run-lamp:v1.2.2', revision: 'b'.repeat(40) }) + line({ revision: 'c'.repeat(40) }));
 const baseline = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [] };
 await writeFile(join(folder, 'handover.json'), JSON.stringify(baseline));
 await writeFile(join(root, 'starter-wakes.json'), JSON.stringify(nextWork(baseline, {}, null).next));
 await launcher(rer, '1.2.3');
 await writeFile(rer, `import { appendFileSync, readFileSync } from 'node:fs';
${versionCommand}
const [, , area, command, tool, ...args] = process.argv;
if (area !== 'business' || command !== 'call' || args.join() !== '--json') process.exit(1);
appendFileSync('calls', tool + '\\n');
process.stdout.write(tool === 'read_handover' ? readFileSync('handover.json') : '{"apps":[]}');
`);
 await writeFile(agent, manager, { mode: 0o755 });
 await writeFile(settings, JSON.stringify({
  folder, harness: fileURLToPath(new URL('..', import.meta.url)), agent: { kind: 'claude', bin: agent },
  node: process.execPath, rer, origin: 'https://business.example', releaseIntake: 'immediate', env: { HOME: root, PATH: process.env.PATH },
 }), { mode: 0o600 });
 const start = () => {
  service = spawn(process.execPath, ['--import', new URL('./fixtures/short-poll.mjs', import.meta.url).href,
   fileURLToPath(new URL('main.mjs', import.meta.url)), settings], { stdio: 'ignore' });
  exited = new Promise(resolve => service.once('close', resolve));
 };
 const queue = async () => JSON.parse(await readFile(eventFile, 'utf8'));
 const polls = async () => (await readFile(calls, 'utf8')).split('\n').filter(tool => tool === 'read_handover').length;
 const afterPolls = async count => { const from = await polls(); await until(async () => await polls() >= from + count, t.signal); };

 start();
 await until(() => stat(calls), t.signal);
 await afterPolls(3);
 assert.deepEqual((await queue()).pending, []);
 await writeFile(jobs, line(), { flag: 'a' });
 await until(async () => (await queue()).pending.length, t.signal);
 const [row] = (await queue()).pending;
 assert.deepEqual([row.reason, row.releases], ['release_answer', [release]]);
 // The same line again, and a restart, add nothing.
 await writeFile(jobs, line(), { flag: 'a' });
 await afterPolls(3);
 service.kill('SIGTERM');
 assert.equal(await exited, 0);
 start();
 await afterPolls(3);
 assert.deepEqual((await queue()).pending, [row]);
 await rmdir(lock);
 await until(async () => !(await queue()).pending.length, t.signal);
 await afterPolls(3);
 service.kill('SIGTERM');
 assert.equal(await exited, 0);
 const input = await readFile(prompts, 'utf8');
 assert.equal(input.split('Run one scheduled manager pass').length - 1, 1);
 assert.ok(input.includes(`A publisher answered held release ${release} with a release-answer line`));
});

test('routine release and rer signals wait for the daily pass while the company fault answer wakes once', { timeout: 30_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'starter-daily-'));
 const folder = join(root, 'company'), bin = join(root, 'bin');
 const settings = join(root, 'starter.json'), rer = rerPath(folder), agent = join(bin, 'claude');
 const calls = join(folder, 'calls'), prompts = join(folder, 'prompts'), wakeFile = join(root, 'starter-wakes.json');
 const eventFile = join(root, 'starter-events.json'), handover = join(folder, 'handover.json');
 let service, exited;
 t.after(async () => {
  service?.kill('SIGTERM');
  await exited;
  await rm(root, { recursive: true, force: true });
 });
 await mkdir(bin);
 await mkdir(join(folder, 'passes'), { recursive: true });
 await mkdir(join(folder, 'operations'));
 const at = new Date().toISOString();
 const release = { reason: 'release', at };
 const releaseKey = 'lamp:example/run-lamp:v1.2.3', revision = 'a'.repeat(40);
 await writeFile(join(folder, 'passes', 'release-dispositions.json'), JSON.stringify({
  [releaseKey]: { commit: revision, retry_at: '2099-01-01T00:00:00Z' },
 }));
 await writeFile(join(folder, 'operations', 'manager-jobs.md'), '<!-- release-answer ' + JSON.stringify({
  release: releaseKey, revision, prerequisite: 'existing-install', receipt: 'work/release.md',
 }) + ' -->\n');
 const baseline = { stopped: false, wake: [], hand_off: [], sessions: [], wanted: [{
  listing: 'lamp', version: '1.2.2', source_revision: 'old', run_url: 'https://example.test/old',
 }] };
 const notice = { ...baseline, wake: [release], wanted: [{
  listing: 'lamp', version: '1.2.3', source_revision: 'new', run_url: 'https://example.test/new', release_signature: 'new',
 }] };
 await writeFile(wakeFile, JSON.stringify(nextWork(baseline, {}, null).next));
 await writeFile(handover, JSON.stringify(notice));
 await writeFile(eventFile, JSON.stringify({ rer: '1.2.2', seen: {}, pending: [release,
  { reason: 'release_answer', at, releases: [releaseKey] }, { reason: 'rer_updated', at, version: '1.2.3' },
 ] }));
 await launcher(rer, '1.2.3');
 await writeFile(rer, `import { appendFileSync, readFileSync } from 'node:fs';
${versionCommand}
const tool = process.argv[4];
appendFileSync('calls', tool + '\\n');
process.stdout.write(tool === 'read_handover' ? readFileSync('handover.json') : '{"apps":[]}');
`);
 await writeFile(agent, manager, { mode: 0o755 });
 await writeFile(settings, JSON.stringify({
  folder, harness: fileURLToPath(new URL('..', import.meta.url)), agent: { kind: 'claude', bin: agent },
  node: process.execPath, rer, origin: 'https://business.example', env: { HOME: root, PATH: process.env.PATH },
 }), { mode: 0o600 });
 const start = () => {
  service = spawn(process.execPath, ['--import', new URL('./fixtures/short-poll.mjs', import.meta.url).href,
   fileURLToPath(new URL('main.mjs', import.meta.url)), settings], { stdio: 'ignore' });
  exited = new Promise(resolve => service.once('close', resolve));
 };
 const pending = async () => JSON.parse(await readFile(eventFile, 'utf8')).pending;
 const pollCount = async () => (await readFile(calls, 'utf8')).split('\n').filter(name => name === 'read_handover').length;
 start();
 await until(async () => !(await pending()).length && await pollCount() >= 3, t.signal);
 await assert.rejects(stat(prompts), { code: 'ENOENT' });

 const answer = { reason: 'owner_answer', at: new Date().toISOString() };
 await writeFile(handover + '.new', JSON.stringify({ ...notice, wake: [release, answer],
  fault_answers: [{ id: 1, tool: 'seed:penny', fixed_in: '1.1.0', at: answer.at }],
 }));
 await rename(handover + '.new', handover);
 await until(() => stat(prompts), t.signal);
 await until(async () => !(await pending()).length, t.signal);
 service.kill('SIGTERM');
 assert.equal(await exited, 0);
 const first = await readFile(prompts, 'utf8');
 assert.match(first, /owner_answer/);
 assert.match(first, /fault_answers/);
 assert.doesNotMatch(first, /published release woke|answered held release|rer was updated|Daily management pass/);

 const previous = JSON.parse(await readFile(wakeFile, 'utf8'));
 await writeFile(wakeFile, JSON.stringify({ ...previous, dailyAt: Date.now() - 86_400_001 }));
 await launcher(rer, '1.2.2');
 await mkdir(join(folder, 'work'), { recursive: true });
 await writeFile(join(folder, 'work', 'rer-update.result'), 'timestamp refused: registry unavailable\n');
 start();
 await until(async () => JSON.parse(await readFile(wakeFile, 'utf8')).releaseIntakePending, t.signal);
 service.kill('SIGTERM');
 assert.equal(await exited, 0);
 const all = await readFile(prompts, 'utf8');
 assert.ok(all.startsWith(first));
 assert.equal(all.split('Run one scheduled manager pass').length - 1, 2);
 assert.equal(all.split('Daily management pass').length - 1, 1);
 assert.match(all.slice(first.length), /Tool releases, including fault fixes, wait/);
 assert.equal(JSON.parse(await readFile(wakeFile, 'utf8')).releaseIntakePending, true);

 await launcher(rer, '1.2.3');
 start();
 await until(async () => (await readFile(prompts, 'utf8')).includes('Daily tool release intake is due')
  && !JSON.parse(await readFile(wakeFile, 'utf8')).releaseIntakePending, t.signal);
 service.kill('SIGTERM');
 assert.equal(await exited, 0);
 assert.equal((await readFile(prompts, 'utf8')).split('Run one scheduled manager pass').length - 1, 3);
});
