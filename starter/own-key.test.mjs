import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdir, mkdtemp, readFile, realpath, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { nextWork } from './wakes.mjs';

test('with the owner\'s own key a customer wakes a session that enters by it, and an ended key is told once with no other road tried', { timeout: 60_000 }, async t => {
 const root = await realpath(await mkdtemp(join(tmpdir(), 'starter-own-key-'))), keys = join(root, 'creds', 'own-keys');
 const json = async (name, value) => writeFile(join(root, name), JSON.stringify(value), { mode: 0o600 });
 const read = name => readFile(join(root, name), 'utf8').catch(() => '');
 const until = async met => { while (!await met()) await delay(50, undefined, { signal: t.signal }); };
 const lines = async name => (await read(name)).split('\n').filter(Boolean).map(line => JSON.parse(line));
 const baseline = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [] }, key = letter => `rerk_${letter.repeat(64)}`;
 const keep = value => writeFile(join(keys, 'happytohelp'), `https://help.example\n${value}\n`, { mode: 0o600 });
 let starter, exited;
 t.after(async () => { starter?.kill('SIGTERM'); await exited; await rm(root, { recursive: true, force: true }); });
 await mkdir(keys, { recursive: true });
 await keep(key('a'));
 await json('door.json', { key: key('a'), events: [] });
 await json('starter-wakes.json', { ...nextWork(baseline, {}, null).next, nextWakeAt: new Date(Date.now() + 3_600_000).toISOString() });
 await json('starter-events.json', { seen: {}, pending: [], customers: { since: Date.now() - 60_000, seen: {}, waiting: [] } });
 await json('starter.json', { folder: root, harness: fileURLToPath(new URL('..', import.meta.url)), node: process.execPath, rer: join(root, 'rer.mjs'),
  agent: { kind: 'claude', bin: join(root, 'claude') }, env: { HOME: root, PATH: `${root}:${process.env.PATH}` } });
 await writeFile(join(root, 'rer.mjs'), `
 import { appendFileSync } from 'node:fs';
 const [, , , , tool, ...args] = process.argv;
 if (tool === 'app.access') { appendFileSync(${JSON.stringify(join(root, 'access'))}, 'asked'); process.exit(1); }
 if (tool === 'session.report') appendFileSync(${JSON.stringify(join(root, 'reports'))}, JSON.stringify(args) + '\\n');
 console.log(JSON.stringify(tool === 'read_handover' ? ${JSON.stringify(baseline)} : { apps: [{ app: 'happytohelp', name: 'HappyToHelp', address: 'https://help.example/' }] }));
 `);
 await writeFile(join(root, 'door.mjs'), `
 import { readFileSync } from 'node:fs';
 globalThis.fetch = async (url, init) => {
  const { origin, pathname } = new URL(url), door = JSON.parse(readFileSync(${JSON.stringify(join(root, 'door.json'))}, 'utf8'));
  if (pathname === '/.well-known/oauth-protected-resource/mcp') return Response.json({ scopes_supported: ['events:read'] });
  if (origin !== 'https://help.example' || pathname !== '/mcp') return new Response('', { status: 404 });
  if (new Headers(init.headers).get('authorization') !== 'Bearer ' + door.key) return new Response('{}', { status: 401 });
  const { method } = JSON.parse(init.body);
  return Response.json({ result: method === 'tools/list' ? { tools: [{ name: 'happytohelp.outside.list' }] } : { structuredContent: { events: door.events, more: false } } });
 };
 `);
 // The session's own call, as its page has it: door-call.py, whose curl gets the key on standard input.
 await writeFile(join(root, 'curl'), `#!/bin/bash\ncat >> bearers; for last; do :; done; echo "$last" >> addresses\nprintf '{"result":{}}\\n200\\napplication/json'\n`, { mode: 0o755 });
 await writeFile(join(root, 'claude'), '#!/bin/bash\ncat >> prompts\npython3 -I pack/skills/manage-on-schedule/door-call.py happytohelp call happytohelp.conversations.read --scopes happytohelp.conversations.read >/dev/null && echo ended >> sessions\n', { mode: 0o755 });
 const writes = id => ({ id, kind: 'wrote', at: new Date().toISOString(), waits: true, open: { tool: 'happytohelp.conversations.read', args: { id } } });
 await json('door.json', { key: key('a'), events: [writes('ticket-1')] });
 starter = spawn(process.execPath, ['--import', join(root, 'door.mjs'), '--import', fileURLToPath(new URL('fixtures/fast-clock.mjs', import.meta.url)),
  fileURLToPath(new URL('main.mjs', import.meta.url)), join(root, 'starter.json')], { stdio: ['ignore', 'pipe', 'pipe'] });
 let log = '';
 for (const stream of [starter.stdout, starter.stderr]) stream.on('data', data => { log += data; });
 exited = new Promise(resolve => starter.once('close', resolve));

 await until(async () => (await read('sessions')).includes('ended'));
 assert.ok((await read('bearers')).includes(key('a')));
 assert.deepEqual([...new Set((await read('addresses')).trim().split('\n'))], ['https://help.example/mcp']);

 // The owner stops it: told once, however often it is looked at after.
 await json('door.json', { key: key('b'), events: [writes('ticket-2')] });
 await until(async () => (await lines('reports')).some(args => args.includes('--need')));
 await delay(3_000);
 const told = (await lines('reports')).filter(args => args.includes('--need'));
 assert.equal(told.length, 1);
 assert.equal((await read('sessions')).trim(), 'ended');

 // They save a new one, and work goes on by itself.
 await keep(key('b'));
 await until(async () => (await lines('reports')).some(args => args.includes('--withdraw')) && (await read('bearers')).includes(key('b')));
 assert.equal(await read('access'), '');
 for (const text of [log, await read('prompts'), await read('reports'), await read('starter-events.json')]) assert.ok(!text.includes('rerk_'));
});
