import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtemp, readFile, realpath, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { openNow } from './open-now.mjs';
import { nextWork } from './wakes.mjs';

// Two customers wrote just now, one in the desk the owner keeps and one in HappyToHelp's own inbox.
// Answers the first session's command line, prompt and waiting calls.
async function wokenWith(t, requests, history = {}) {
 const root = await realpath(await mkdtemp(join(tmpdir(), 'starter-messages-'))), now = new Date().toISOString();
 const json = async (name, value) => writeFile(join(root, name), JSON.stringify(value), { mode: 0o600 });
 const read = name => readFile(join(root, name), 'utf8').catch(() => '');
 const quiet = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [], requests: [], standing_direction: { words: 'Drafts only.', revision: 1 }, ...history };
 await json('starter-wakes.json', { ...nextWork(quiet, {}, null).next, nextWakeAt: new Date(Date.now() + 3_600_000).toISOString() });
 await json('starter-events.json', { seen: {}, pending: [], customers: { since: Date.now() - 3_600_000, seen: {}, waiting: [], installation: 'one' } });
 await json('starter.json', { folder: root, harness: fileURLToPath(new URL('..', import.meta.url)), node: process.execPath,
  rer: join(root, 'rer.mjs'), agent: { kind: 'claude', bin: join(root, 'claude') }, env: { HOME: root, PATH: process.env.PATH } });
 await writeFile(join(root, 'rer.mjs'), `
 const tool = process.argv[4];
 console.log(JSON.stringify(tool === 'app.access' ? { seed: 'happytohelp', installation_id: 'one', resource: 'https://happytohelp.example/mcp', access_token: 'edge-token', expires_in: 86400 }
  : tool === 'read_handover' ? ${JSON.stringify({ ...quiet, requests })} : { apps: [{ app: 'happytohelp', installation_id: 'one', address: 'https://127.0.0.1/' }] }));
 `);
 const events = Object.entries({ a: 'happytohelp.outside_desk.read', b: 'happytohelp.conversations.read' })
  .map(([id, tool]) => ({ id: 'message-' + id, kind: 'wrote', at: now, waits: true, open: { tool, args: { id: 'ticket-' + id } } }));
 await writeFile(join(root, 'door.mjs'), `
 globalThis.fetch = async (url, init) => {
  if (new URL(url).pathname.startsWith('/.well-known/')) return Response.json({ scopes_supported: ['events:read'] });
  const { method } = JSON.parse(init.body);
  return Response.json({ result: method === 'tools/list' ? { tools: [{ name: 'happytohelp.outside.list' }] } : { structuredContent: { events: ${JSON.stringify(events)}, more: false } } });
 };
 `);
 await writeFile(join(root, 'claude'), '#!/bin/bash\nprintf "%s\\n" "$*" > args\ncat > prompt.part\nmv prompt.part prompt\n', { mode: 0o755 });
 const starter = spawn(process.execPath, ['--import', join(root, 'door.mjs'), '--import', fileURLToPath(new URL('fixtures/short-poll.mjs', import.meta.url)),
  fileURLToPath(new URL('main.mjs', import.meta.url)), join(root, 'starter.json')], { stdio: 'ignore' });
 const exited = new Promise(resolve => starter.once('close', resolve));
 t.after(async () => { starter.kill('SIGTERM'); await exited; await rm(root, { recursive: true, force: true }); });
 while (!await read('prompt')) await delay(50, undefined, { signal: t.signal });
 const prompt = await read('prompt');
 return { prompt, args: await read('args'), waiting: await read(/--args-file (\S+)/.exec(prompt)?.[1] ?? 'none') };
}

test('customers’ messages alone start one small session that reads them all', { timeout: 30_000 }, async t => {
 const { prompt, args, waiting } = await wokenWith(t, []);
 assert.ok(prompt.includes(await readFile(new URL('../company/README.md', import.meta.url), 'utf8')), 'the company’s own page comes with it');
 assert.match(args, /--system-prompt-file \S+customer-messages\.md --tools Bash /);
 assert.match(prompt, /Drafts only\./);
 for (const call of ['{"name":"happytohelp.outside_desk.read","arguments":{"id":"ticket-a"}}', '{"name":"happytohelp.conversations.read","arguments":{"id":"ticket-b"}}']) assert.ok(waiting.includes(call), waiting);
});

test('messages beside other work reach the ordinary manager', { timeout: 30_000 }, async t => {
 const { prompt, args } = await wokenWith(t, [{ id: '11111111-1111-4111-8111-111111111111', asked_at: new Date().toISOString(), state: 'open', words: 'Close the shop page.' }]);
 assert.doesNotMatch(args, /customer-messages/);
 assert.match(prompt, /ticket-a/);
 assert.match(prompt, /Close the shop page\./);
});

const draftRequest = { id: '11111111-1111-4111-8111-111111111111', asked_at: new Date().toISOString(), state: 'open', words: 'Check the draft.' };
for (const work of [false, true]) for (const overflow of [false, true]) {
 test(`the ${work ? 'work' : 'message'} prompt keeps a fresh No and distinct holds when older answers ${overflow ? 'overflow' : 'fit'}`, { timeout: 30_000 }, async t => {
  const at = '2020-01-01T00:00:00Z', now = new Date().toISOString();
  const requests = work ? [draftRequest] : [];
  const old = { id: 1, at, request_id: 'earlier', answer: 'yes', words: overflow ? 'x'.repeat(24_000) : 'Just this once.' };
  const decision_questions = [{ id: 1, request_id: 'earlier', words: 'Make an exception?' }];
  const no = { id: 2, class: 'refund', request_id: 'later', at: now, answer: 'no', words: 'No.' };
  const done = { approval_id: 'first', at, outcome: 'executed' };
  const refused = { approval_id: 'second', at: now, outcome: 'rejected' };
  const current = [{ ...refused, native_reference: 'Desk/A', outcome: 'executed' }, { ...refused, native_reference: 'desk/a' }, refused];
  const wanted = [{ listing: 'desk', owner_rule: 'Drafts only.' }];
  const { prompt } = await wokenWith(t, requests, { decision_questions, decision_answers: [old, no], held_call_answers: [done, ...current], wanted });
  const line = prompt.split('\n').find(line => line.includes('"held_call_answers":'));
  const text = line.slice(line.indexOf('{'));
  assert.ok(text.length <= 24_000);
  const open = JSON.parse(text);
  assert.deepEqual(open.decision_questions, decision_questions);
  assert.deepEqual(open.decision_answers, overflow ? [no] : [old, no]);
  assert.deepEqual(open.held_call_answers, overflow ? current : [done, ...current]);
  assert.equal(open.older_decision_answers, overflow ? 1 : undefined);
  assert.equal(open.older_held_call_answers, overflow ? 1 : undefined);
  assert.deepEqual(open.requests, work ? requests : undefined);
  assert.deepEqual(open.wanted, work ? wanted : undefined);
  assert.ok(prompt.includes('rer business call read_handover --json'));
 });
}

for (const work of [false, true]) {
 const requests = work ? [draftRequest] : [];
 test(`the ${work ? 'work' : 'message'} prompt calls for a full read when current answers alone overflow`, { timeout: 30_000 }, async t => {
  const { prompt, args } = await wokenWith(t, requests, { decision_answers: [{ id: 2, answer: 'no', words: 'x'.repeat(24_000) }] });
  assert.equal(args.includes('customer-messages.md'), !work);
  assert.ok(!prompt.includes('"decision_answers":'));
  assert.ok(prompt.includes('rer business call read_handover --json'));
  assert.ok(prompt.includes('native_reference'));
 });
}

test('even the count of older held calls cannot displace a current opening at the limit', () => {
 const current = { decision_answers: [{ id: 1, answer: 'no' }], standing_direction: { words: '' } };
 current.standing_direction.words = 'x'.repeat(24_000 - JSON.stringify(current).length);
 const held_call_answers = [{ approval_id: 'first', at: '2020-01-01T00:00:00Z', outcome: 'executed' }];
 const text = openNow({ ...current, held_call_answers });
 assert.equal(text.length, 24_000);
 assert.deepEqual(JSON.parse(text), current);
 const decision_answers = [{ id: 2, at: '2020-01-01T00:00:00Z', answer: 'yes' }, ...current.decision_answers];
 assert.deepEqual(JSON.parse(openNow({ ...current, decision_answers, held_call_answers })), current);
 current.standing_direction.words += 'x';
 assert.equal(openNow({ ...current, held_call_answers }), '');
});
