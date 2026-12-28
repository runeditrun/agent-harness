import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtemp, readFile, realpath, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { nextWork } from './wakes.mjs';

// Two customers wrote just now, one in the desk the owner keeps and one in HappyToHelp's own inbox.
// Answers the first session's command line, prompt and waiting calls.
async function wokenWith(t, requests) {
 const root = await realpath(await mkdtemp(join(tmpdir(), 'starter-messages-'))), now = new Date().toISOString();
 const json = async (name, value) => writeFile(join(root, name), JSON.stringify(value), { mode: 0o600 });
 const read = name => readFile(join(root, name), 'utf8').catch(() => '');
 const quiet = { stopped: false, wake: [], sessions: [], hand_off: [], requests: [], standing_direction: { words: 'Drafts only.', revision: 1 },
  grants: [{ id: 'grant-one', name: 'Cloudflare', state: 'approved' }],
  wanted: [{ listing: 'happytohelp', owner_rule: 'Freshdesk stays in charge.', owner_workflow: 'Only read the desk.' }, { listing: 'stump' }] };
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
 for (const words of [/Drafts only\./, /Freshdesk stays in charge\./, /Only read the desk\./]) assert.match(prompt, words);
 assert.doesNotMatch(prompt, /grant-one|stump/);
 for (const call of ['{"name":"happytohelp.outside_desk.read","arguments":{"id":"ticket-a"}}', '{"name":"happytohelp.conversations.read","arguments":{"id":"ticket-b"}}']) assert.ok(waiting.includes(call), waiting);
});

test('messages beside other work reach the ordinary manager', { timeout: 30_000 }, async t => {
 const { prompt, args } = await wokenWith(t, [{ id: '11111111-1111-4111-8111-111111111111', asked_at: new Date().toISOString(), state: 'open', words: 'Close the shop page.' }]);
 assert.doesNotMatch(args, /customer-messages/);
 assert.match(prompt, /ticket-a/);
 for (const words of [/Close the shop page\./, /Only read the desk\./, /grant-one/]) assert.match(prompt, words);
});
