import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdir, mkdtemp, readFile, rename, rm, rmdir, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { harnessWatch } from './install.mjs';
import { answeredMeanwhile, handoverSeen, observeAnswers } from './open-now.mjs';
import { nextWork, queueWaited } from './wakes.mjs';
import { running } from './fixtures/running.mjs';


const manager = String.raw`#!/usr/bin/env node
const fs = require('node:fs');
const prompt = fs.readFileSync(0, 'utf8');
fs.appendFileSync('prompts', prompt + '\n');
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
 await writeFile(join(root, 'starter-wakes.json'), JSON.stringify(running(nextWork(baseline, {}, null).next)));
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
 // Reads only.
 assert.deepEqual(new Set((await readFile(calls, 'utf8')).trim().split('\n')), new Set(['read_handover', 'installations.list']));
});

test('an answer wakes a session unless one that ran dealt with it, or its tool carried the call out and nobody waits for that', { timeout: 120_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'starter-meanwhile-'));
 const folder = join(root, 'company'), bin = join(root, 'bin');
 const settings = join(root, 'starter.json'), rer = join(root, 'rer.mjs'), agent = join(bin, 'claude');
 const handoverPath = join(folder, 'handover.json'), eventFile = join(root, 'starter-events.json');
 let service, exited;
 t.after(async () => {
  service?.kill('SIGTERM');
  await exited;
  await rm(root, { recursive: true, force: true });
 });
 await mkdir(join(folder, 'record'), { recursive: true });
 await mkdir(join(folder, 'passes'));
 await mkdir(bin);
 const held = ['b3315d39-4d7b-4348-9306-3d11a5151ae5', '0c52a7de-9e14-4f0b-8a66-71d2f3b4c5d6'], more = ['3a64b0a8-bfaa-48e1-a6e1-bf58ff1130ae', '7b1c2d3e-4f50-4a6b-8c7d-9e0f1a2b3c4d', '5e0d9c1a-2b3c-4d5e-8f60-718293a4b5c6'];
 const named = 'adec7813-e41f-420b-a452-ebfa738f0159', unnamed = '63bb414b-5a38-432b-b8df-5656034c1d66';
 const baseline = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [], decision_answers: [],
  open_asks: held.map(id => ({ class: 'company_review', session: 'first', reference: `first/review in happytohelp ${id.replaceAll('-', ' ')}`, asked_at: new Date().toISOString() })) };
 await writeFile(handoverPath, JSON.stringify(baseline));
 await writeFile(join(root, 'starter-wakes.json'), JSON.stringify({ ...running(nextWork(baseline, {}, null).next), nextWakeAt: new Date(Date.now() - 1000).toISOString() }));
 await writeFile(rer, `import { readFileSync } from 'node:fs';
process.stdout.write(process.argv[4] === 'read_handover' ? readFileSync('handover.json') : '{"apps":[]}');
`);
 // While the first session runs the owner gives answer 7 and then a yes to the first call a tool held, and it says both. While the
 // second runs they answer 7 again, and while the third runs they answer the second held call: each only leaves the first one's line.
 // The fifth goes on after a call that is still held.
 await writeFile(agent, String.raw`#!/usr/bin/env node
const fs = require('node:fs');
fs.appendFileSync('prompts', fs.readFileSync(0, 'utf8') + '\n\u0000\n');
const session = fs.readFileSync('prompts', 'utf8').split('\n\u0000\n').length - 1;
const change = to => {
 const at = new Date().toISOString(), now = JSON.parse(fs.readFileSync('handover.json', 'utf8'));
 fs.writeFileSync('handover.new', JSON.stringify({ ...now, wake: [{ reason: 'owner_answer', at }], ...to(now, at) }));
 fs.renameSync('handover.new', 'handover.json');
};
const answer = words => change((now, at) => ({ decision_answers: [...now.decision_answers.filter(({ id }) => id !== 7), { id: 7, at, words }] }));
const yes = () => change(now => ({ open_asks: now.open_asks.slice(1) }));
if (session === 1) { answer('Answer 7'); setTimeout(yes, 800); }
if (session === 2) answer('Answer 7 again');
if (session === 3) yes();
// Each rejection first appears already answered. Only the sixth session names it. The seventh names just the ordinary answer.
if (session === 6 || session === 7) change((now, at) => ({
 independent_owner_answer_at: at,
 held_call_answers: [{ approval_id: session === 6 ? '${named}' : '${unnamed}', outcome: 'rejected', at: new Date(Date.parse(at) + 1).toISOString() }, ...now.held_call_answers],
 ...(session === 7 && { open_asks: [], decision_answers: [...now.decision_answers,
  { id: 9, class: 'refund', session: 'order', at: new Date(Date.parse(at) - 20).toISOString() }] }),
}));
const answered = session === 6 ? '${named}' : session === 7 ? '9' : '7 ${held[0]}';
setTimeout(() => fs.writeFileSync('record/next-session', new Date(Date.now() + 7200000).toISOString() + '\nanswered ' + answered + '\n' + (session === 5 ? 'waiting ${more[2]}\n' : '')), 1800);
`, { mode: 0o755 });
 await writeFile(settings, JSON.stringify({
  folder, harness: fileURLToPath(new URL('..', import.meta.url)), agent: { kind: 'claude', bin: agent },
  node: process.execPath, rer, origin: 'https://business.example', env: { HOME: root, PATH: process.env.PATH },
 }), { mode: 0o600 });
 service = spawn(process.execPath, ['--import', new URL('./fixtures/short-poll.mjs', import.meta.url).href,
  fileURLToPath(new URL('main.mjs', import.meta.url)), settings], { stdio: 'ignore' });
 exited = new Promise(resolve => service.once('close', resolve));
 const prompts = async () => (await readFile(join(folder, 'prompts'), 'utf8')).split('\n\u0000\n').filter(Boolean);
 const settled = async count => {
  await until(async () => (await prompts()).length >= count && Date.parse(JSON.parse(await readFile(join(root, 'starter-wakes.json'), 'utf8')).nextWakeAt) > Date.now()
   && !JSON.parse(await readFile(eventFile, 'utf8')).pending.length, t.signal);
  await delay(2000, undefined, { signal: t.signal });
  assert.equal((await prompts()).length, count);
 };
 await settled(1);
 const now = JSON.parse(await readFile(handoverPath, 'utf8')), at = new Date().toISOString();
 await writeFile(handoverPath + '.new', JSON.stringify({ ...now, wake: [{ reason: 'owner_answer', at }], decision_answers: [...now.decision_answers, { id: 8, at, words: 'Answer 8' }] }));
 await rename(handoverPath + '.new', handoverPath);
 await settled(4);
 const [, second, third] = await prompts();
 assert.ok(second.includes('Answer 8') && !second.includes('Answer 7 again') && third.includes('Answer 7 again'));

 // From here on the Business says what became of each held call, and moves a second time for all but those carried out.
 let independent = JSON.parse(await readFile(handoverPath, 'utf8')).wake[0].at;
 const became = async (id, outcome, open_asks = []) => {
  const now = JSON.parse(await readFile(handoverPath, 'utf8')), at = new Date().toISOString();
  if (outcome !== 'executed') independent = at;
  await writeFile(handoverPath + '.new', JSON.stringify({ ...now, open_asks, wake: [{ reason: 'owner_answer', at }], independent_owner_answer_at: independent,
   held_call_answers: [{ approval_id: id, tool: 'happytohelp.conversations.reply', outcome, at }, ...now.held_call_answers ?? []] }));
  await rename(handoverPath + '.new', handoverPath);
 };
 await became(more[0], 'executed');
 await settled(4);
 await became(more[1], 'rejected');
 await settled(5);
 await became(more[2], 'executed');
 await settled(6);
 const [, , , , fifth, sixth] = await prompts();
 assert.ok(fifth.includes(`"approval_id":"${more[1]}","tool":"happytohelp.conversations.reply","outcome":"rejected"`) && sixth.includes(`"waited_for":"${more[2]}"`));
 await became('5bc763ae-5f64-4d73-bd18-0f5f11de5e6a', 'uncertain', [{ class: 'refund', session: 'order', reference: '9', asked_at: new Date().toISOString() }]);
 await settled(8);
 assert.ok((await prompts())[7].includes(unnamed));
});

const shared = 'edab7372-020f-4574-b63d-200e3212242f';
const at = new Date().toISOString();
const refused = { approval_id: shared, at, outcome: 'rejected' };
const first = { ...refused, native_reference: 'desk/A' }, second = { ...refused, native_reference: 'desk/a' };

test('one acknowledgement covers only a unique hold throughout the pass', () => {
 const wake = [{ reason: 'owner_answer', at }];
 const finish = (before, after, during) => {
  const seen = handoverSeen({ held_call_answers: before });
  if (during) observeAnswers(seen, { wake, held_call_answers: during });
  return answeredMeanwhile(wake, seen, { wake, held_call_answers: after }, { answered: [shared], writtenAt: Date.parse(at) + 1 });
 };
 for (const row of [first, refused]) assert.deepEqual(finish([], [row], [row]), wake);
 assert.deepEqual(finish([first], [first, second]), []);
 assert.deepEqual(finish([], [second], [first]), []);
 assert.deepEqual(finish([], [first, refused]), []);
 assert.deepEqual(finish([], [first, { ...second, outcome: 'executed' }]), []);
});

test('a named decision cannot hide another held reply at the same instant', () => {
 const wake = [{ reason: 'owner_answer', at }], decision_answers = [{ id: 7, at }];
 for (const [old, next] of [[first, second], [refused, refused]]) {
  const before = { held_call_answers: [old] }, after = { wake, decision_answers, held_call_answers: [old, next] };
  const said = { answered: ['7'], writtenAt: Date.parse(at) + 1 };
  assert.deepEqual(answeredMeanwhile(wake, handoverSeen(before), after, said), []);
  assert.deepEqual(answeredMeanwhile(wake, handoverSeen(before), { ...after, ...before }, said), wake);
 }
});

test('a disappearing legacy review cannot stand for two holds', () => {
 const wake = [{ reason: 'owner_answer', at }], said = { answered: [shared], writtenAt: Date.now() };
 const ask = { class: 'company_review', session: 'first', reference: 'review ' + shared, asked_at: at };
 const other = { ...ask, session: 'second' };
 for (const open_asks of [[ask, other], [ask]]) {
  assert.deepEqual(answeredMeanwhile(wake, handoverSeen({ open_asks }), { wake, open_asks: [other] }, said), []);
 }
});

test('a wait stays open if the executed call could belong to another installation', () => {
 const events = { pending: [], waits: { [shared]: 'open' } };
 const done = { ...first, outcome: 'executed' };
 for (const other of [second, refused]) {
  const handover = { held_call_answers: [done, other] };
  assert.deepEqual(queueWaited(handover, events, { waiting: [], answered: [shared] }), events);
  assert.deepEqual(queueWaited(handover, events, { waiting: [], answered: [] }), events);
 }
});

for (const pair of [[first, second], [refused, refused]]) {
 test(`one answered id leaves a return for two holds ${pair[0].native_reference ? 'with distinct' : 'without'} references`, { timeout: 30_000 }, async t => {
  const folder = await mkdtemp(join(tmpdir(), 'starter-holds-'));
  await mkdir(join(folder, 'record'));
  const settings = join(folder, 'starter.json'), rer = join(folder, 'rer.mjs'), agent = join(folder, 'claude');
  const before = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [], held_call_answers: [] };
  const after = { ...before, wake: [{ reason: 'owner_answer', at }], held_call_answers: pair };
  await writeFile(join(folder, 'starter-wakes.json'), JSON.stringify({ ...nextWork(before, {}, null).next, nextWakeAt: at }));
  await writeFile(rer, `import { existsSync } from 'node:fs';
console.log(JSON.stringify(process.argv[4] !== 'read_handover' ? { apps: [] }
 : existsSync('record/next-session') ? ${JSON.stringify(after)} : ${JSON.stringify(before)}));`);
  await writeFile(agent, manager + `
fs.writeFileSync('record/next-session', new Date(Date.now() + 3600000).toISOString() + '\\nanswered ${shared}\\n');
`, { mode: 0o755 });
  await writeFile(settings, JSON.stringify({
   folder, harness: fileURLToPath(new URL('..', import.meta.url)), agent: { kind: 'claude', bin: agent },
   node: process.execPath, rer, origin: 'https://business.example', env: { HOME: folder, PATH: process.env.PATH },
  }), { mode: 0o600 });
  const service = spawn(process.execPath, ['--import', new URL('./fixtures/short-poll.mjs', import.meta.url).href,
   fileURLToPath(new URL('main.mjs', import.meta.url)), settings], { stdio: 'ignore' });
  const exited = new Promise(resolve => service.once('close', resolve));
  t.after(async () => { service.kill('SIGTERM'); await exited; await rm(folder, { recursive: true, force: true }); });
  await until(async () => (await readFile(join(folder, 'prompts'), 'utf8')).includes(JSON.stringify(pair)), t.signal);
 });
}

test('a session its plan’s limit cut off goes on by itself once the plan has room, though what woke it is over by then', { timeout: 60_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'starter-goes-on-'));
 const folder = join(root, 'company'), bin = join(root, 'bin'), settings = join(root, 'starter.json'), rer = join(root, 'rer.mjs'), agent = join(bin, 'claude');
 let service, exited;
 t.after(async () => {
  service?.kill('SIGTERM');
  await exited;
  await rm(root, { recursive: true, force: true });
 });
 await mkdir(folder);
 await mkdir(bin);
 const baseline = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [] };
 const request = { id: '0d8f6c1e-3a52-4c7e-9b1a-2f4e5d6c7b8a', words: 'Set our time zone.', asked_at: new Date().toISOString(), state: 'open' };
 await writeFile(join(folder, 'handover.json'), JSON.stringify({ ...baseline, requests: [request] }));
 await writeFile(join(root, 'starter-wakes.json'), JSON.stringify(running(nextWork(baseline, {}, null).next)));
 await writeFile(rer, `import { appendFileSync, readFileSync } from 'node:fs';
if (process.argv[4] === 'read_handover') appendFileSync('polls', '.');
process.stdout.write(process.argv[4] === 'read_handover' ? readFileSync('handover.json') : '{"apps":[]}');
`);
 // The first session answers the request, so the Business no longer lists it, and meets the limit with work still to do. So does the second.
 await writeFile(agent, String.raw`#!/usr/bin/env node
const fs = require('node:fs');
const prompt = fs.readFileSync(0, 'utf8'), resetsAt = Date.now() / 1000 + 2;
fs.appendFileSync('sessions', JSON.stringify({ prompt, at: Date.now() / 1000, resetsAt }) + '\n');
if (fs.readFileSync('sessions', 'utf8').trim().split('\n').length < 3) {
 fs.writeFileSync('handover.new', JSON.stringify(${JSON.stringify(baseline)}));
 fs.renameSync('handover.new', 'handover.json');
 console.log(JSON.stringify({ type: 'assistant', message: { role: 'assistant', content: [{ type: 'text', text: 'Working' }] } }));
 console.log(JSON.stringify({ type: 'result', is_error: true, num_turns: 46, usage: { output_tokens: 900 }, api_error_type: 'rate_limit_error', resetsAt, result: "You've hit your 5-hour limit" }));
 process.exitCode = 1;
}
`, { mode: 0o755 });
 await writeFile(settings, JSON.stringify({
  folder, harness: fileURLToPath(new URL('..', import.meta.url)), agent: { kind: 'claude', bin: agent },
  node: process.execPath, rer, origin: 'https://business.example', env: { HOME: root, PATH: process.env.PATH },
 }), { mode: 0o600 });
 service = spawn(process.execPath, ['--import', new URL('./fixtures/short-poll.mjs', import.meta.url).href,
  fileURLToPath(new URL('main.mjs', import.meta.url)), settings], { stdio: 'ignore' });
 exited = new Promise(resolve => service.once('close', resolve));
 const sessions = async () => (await readFile(join(folder, 'sessions'), 'utf8')).trim().split('\n').map(line => JSON.parse(line));
 await until(async () => (await sessions()).length === 3, t.signal);
 // It ended well: nothing is left to go on with.
 const polls = async () => (await stat(join(folder, 'polls'))).size, ended = await polls();
 await until(async () => await polls() >= ended + 10, t.signal);
 const [first, second, third, ...more] = await sessions();
 assert.deepEqual(more, []);
 assert.ok(first.prompt.includes(request.id) && !second.prompt.includes(request.id));
 // Each waited for the plan, and was told where the cut work is.
 for (const [cut, on] of [[first, second], [second, third]]) assert.ok(on.at >= cut.resetsAt && /cut off in the middle.*-claude\.log/s.test(on.prompt));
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
 const snapshot = join(root, 'starter-wakes.json'), booked = later(7 * 60_000);
 await writeFile(snapshot, JSON.stringify({ ...nextWork(baseline, {}, null).next, nextWakeAt: booked }));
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
 // The three early passes leave the imminent appointment intact.
 assert.equal(JSON.parse(await readFile(snapshot, 'utf8')).nextWakeAt, booked);
 // One pass per request; the four queued handover wakes ride on the first pass and are each named once.
 assert.equal(input.split('Run one scheduled manager pass').length - 1, 3);
 for (const { id } of [mine, followUp]) assert.equal(input.split(`request ${id}`).length - 1, 1);
 for (const wake of [queuedLegacy, bridge, first, second]) assert.equal(input.split(`Business handover wake: ${JSON.stringify(wake)}`).length - 1, 1);
 // The owner's words are in the prompt; a request another computer is working on is not.
 assert.ok(input.includes(mine.words) && !input.includes(theirs.id) && !input.includes('New work in the Business handover'));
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
 await writeFile(join(root, 'starter-wakes.json'), JSON.stringify(running(nextWork(baseline, {}, null).next)));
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
