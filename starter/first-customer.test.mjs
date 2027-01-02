import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdir, mkdtemp, readFile, realpath, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';

test('a customer who writes just after setup ends is named to the first session, and one who waited before is not', { timeout: 30_000 }, async t => {
 const root = await realpath(await mkdtemp(join(tmpdir(), 'starter-first-customer-'))), file = name => join(root, name);
 const read = name => readFile(file(name), 'utf8').catch(() => '');
 await mkdir(file('passes'));
 await writeFile(file('starter.json'), JSON.stringify({ folder: root, harness: fileURLToPath(new URL('..', import.meta.url)), node: process.execPath, origin: 'https://business.example',
  rer: file('rer.mjs'), agent: { kind: 'claude', bin: file('claude') }, env: { HOME: root, PATH: process.env.PATH } }), { mode: 0o600 });
 // The tool is there once setup is finished, and a customer writes a moment later, before the starter can look.
 await writeFile(file('rer.mjs'), `
 import { appendFileSync, existsSync, readFileSync, writeFileSync } from 'node:fs';
 const root = ${JSON.stringify(root)}, [, , , , tool, ...args] = process.argv, arg = name => args[args.indexOf('--' + name) + 1];
 const reports = () => existsSync(root + '/reports') ? readFileSync(root + '/reports', 'utf8').trim().split('\\n').map(line => JSON.parse(line)) : [];
 let out = {};
 if (tool === 'read_handover') out = { stopped: false, wake: [], hand_off: [], wanted: [], sessions: reports().reverse() };
 if (tool === 'installations.list') out = { apps: existsSync(root + '/queue') ? [{ app: 'happytohelp', address: 'https://127.0.0.1/' }] : [] };
 if (tool === 'app.access') out = { seed: 'happytohelp', installation_id: 'one', resource: 'https://happytohelp.example/mcp', access_token: 'edge-token', expires_in: 86400 };
 if (tool === 'session.report') {
  const row = { session: arg('session'), state: arg('state'), at: new Date().toISOString() };
  if (row.state === 'finished') writeFileSync(root + '/queue', JSON.stringify([['message-before', -60_000], ['message-after', 1]].map(([id, ms]) => (
   { id, kind: 'wrote', at: new Date(Date.parse(row.at) + ms).toISOString(), waits: true, open: { tool: 'happytohelp.conversations.read', args: { id } } }))));
  appendFileSync(root + '/reports', JSON.stringify(row) + '\\n');
  out = { ...row, supersedes: arg('supersedes') };
 }
 console.log(JSON.stringify(out));
 `);
 await writeFile(file('door.mjs'), `
 import { readFileSync } from 'node:fs';
 globalThis.fetch = async (url, init) => {
  if (new URL(url).pathname.startsWith('/.well-known/')) return Response.json({ scopes_supported: ['events:read'] });
  return Response.json({ result: JSON.parse(init.body).method === 'tools/list' ? { tools: [{ name: 'happytohelp.outside.list' }] }
   : { structuredContent: { events: JSON.parse(readFileSync(${JSON.stringify(file('queue'))}, 'utf8')), more: false } } });
 };
 `);
 await writeFile(file('claude'), `#!/bin/bash
brief=$(cat); session=$(printf '%s' "$brief" | grep -o 'session setup-[0-9a-f-]*' | head -1 | cut -d' ' -f2)
if [ -n "$session" ]; then ${JSON.stringify(process.execPath)} ${JSON.stringify(file('rer.mjs'))} business call session.report --session "$session" --state finished > /dev/null
else printf '%s\\n' "$brief" >> ${JSON.stringify(file('prompts'))}; fi
`, { mode: 0o755 });
 const starter = spawn(process.execPath, ['--import', file('door.mjs'), '--import', fileURLToPath(new URL('fixtures/short-poll.mjs', import.meta.url)),
  fileURLToPath(new URL('main.mjs', import.meta.url)), file('starter.json')], { stdio: 'ignore' });
 const exited = new Promise(resolve => starter.once('close', resolve));
 t.after(async () => { starter.kill('SIGTERM'); await exited; await rm(root, { recursive: true, force: true }); });
 while (!JSON.parse(await read('starter-wakes.json') || '{"firstManagementPending":true}').nextWakeAt || !await read('prompts')) await delay(50, undefined, { signal: t.signal });
 await delay(1000);
 const prompts = await read('prompts');
 assert.equal(prompts.split('What woke this session').length, 2);
 assert.match(prompts, /message-after/);
 assert.doesNotMatch(prompts, /message-before/);
});
