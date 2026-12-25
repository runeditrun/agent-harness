import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { nextWork } from './wakes.mjs';

const minutes = n => new Date(Date.now() - n * 60_000).toISOString();

test('any tool that offers the read about people outside wakes the manager once for who waits, and a tool without it is left alone', { timeout: 60_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'starter-outside-')), next = new Date(Date.now() + 3_600_000).toISOString();
 const json = async (name, value) => writeFile(join(root, name), JSON.stringify(value), { mode: 0o600 });
 const read = name => readFile(join(root, name), 'utf8').catch(() => '');
 const baseline = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [] };
 let starter, exited;
 const stop = async () => { starter?.kill('SIGTERM'); await exited; };
 t.after(async () => { await stop(); await rm(root, { recursive: true, force: true }); });
 const known = minutes(20);
 await json('starter-wakes.json', { ...nextWork(baseline, {}, null).next, nextWakeAt: next });
 // The help desk's own reader has already woken a session for message-1, before the tool offered the general read.
 await json('starter-events.json', { seen: {}, pending: [], customers: { since: Date.parse(minutes(60)), seen: { 'message-1': Date.parse(known) }, waiting: [] } });
 await json('starter.json', {
  folder: root, harness: fileURLToPath(new URL('..', import.meta.url)), node: process.execPath,
  rer: join(root, 'rer.mjs'), agent: { kind: 'claude', bin: join(root, 'claude') }, env: { HOME: root, PATH: process.env.PATH },
 });
 await writeFile(join(root, 'rer.mjs'), `
 const tool = process.argv[4], { seed, scopes } = JSON.parse(process.argv[6] ?? '{}');
 if (tool === 'app.access' && (seed === 'plain' || scopes.join() !== 'events:read')) process.exit(1);
 console.log(JSON.stringify(tool === 'app.access' ? { seed, installation_id: 'one', resource: 'https://' + seed + '.example/mcp', access_token: 'edge-token', expires_in: 86400 }
  : tool === 'read_handover' ? ${JSON.stringify(baseline)} : { apps: ['workshop', 'plain', 'happytohelp'].map((app, i) => ({ app, address: 'https://127.0.0.' + (i + 1) + '/' })) }));
 `);
 await writeFile(join(root, 'paired-doors.mjs'), `
 import { readFileSync } from 'node:fs';
 globalThis.fetch = async (url, init) => {
  const { hostname, pathname } = new URL(url), app = ['workshop', 'plain', 'happytohelp'][hostname.split('.')[3] - 1] ?? hostname.split('.')[0];
  if (pathname === '/.well-known/oauth-protected-resource/mcp') {
   if (init.headers) throw Error('a public read carries no access');
   return app === 'plain' ? new Response('', { status: 404 }) : Response.json({ scopes_supported: ['events:read'] });
  }
  if (app === 'plain') throw Error('a tool without the read was called');
  const { method, params } = JSON.parse(init.body);
  if (method === 'tools/list') return Response.json({ result: { tools: [{ name: app + '.events.list' }, { name: app + '.outside.list' }] } });
  if (params.name !== app + '.outside.list') throw Error('wrong read');
  const events = JSON.parse(readFileSync(${JSON.stringify(join(root, 'queue.json'))}, 'utf8'))[app].filter(event => event.at >= params.arguments.since);
  return Response.json({ result: { structuredContent: { events, more: false } } });
 };
 `);
 await writeFile(join(root, 'claude'), '#!/bin/bash\n{ cat; echo; } >> prompts\n', { mode: 0o755 });
 const start = async () => {
  await stop();
  starter = spawn(process.execPath, ['--import', join(root, 'paired-doors.mjs'), '--import', fileURLToPath(new URL('fixtures/short-poll.mjs', import.meta.url)), fileURLToPath(new URL('main.mjs', import.meta.url)), join(root, 'starter.json')], { stdio: 'ignore' });
  exited = new Promise(resolve => starter.once('close', resolve));
  for (;;) {
   const { pid, watches } = JSON.parse(await read('starter-watch.json') || '{}');
   if (pid === starter.pid && watches.workshop?.fulfilled && watches.happytohelp?.fulfilled) return;
   await delay(50, undefined, { signal: t.signal });
  }
 };
 const sessions = async () => (await read('prompts')).split('What woke this session').length - 1;
 const until = async count => { while (await sessions() < count || JSON.parse(await read('starter-events.json'))['outside:workshop'].waiting.some(row => !row.note)) await delay(50, undefined, { signal: t.signal }); };
 const event = (id, kind, at, waits, args = { classId: 'pottery', changedSince: at }) => ({ id, kind, at, waits, open: { tool: 'workshop.classes.people', args } });
 const queue = { workshop: [event('old-1', 'signed_up', minutes(5), true)],
  happytohelp: [{ id: 'message-1', kind: 'wrote', at: known, waits: true, open: { tool: 'happytohelp.conversations.read', args: { id: 'ticket-1' } } }] };
 await json('queue.json', queue);
 await start();
 const first = minutes(4);
 queue.workshop.push(event('new-1', 'signed_up', first, true), event('new-2', 'signed_up', minutes(3), true), event('moved-1', 'changed', minutes(3), false));
 await json('queue.json', queue);
 await start();
 await until(1);
 // Another sign-up within the hour waits for the hour. Somebody who writes starts a session at once, and takes it along.
 queue.workshop.push(event('new-3', 'signed_up', minutes(3), true));
 await json('queue.json', queue);
 await start();
 await delay(1_000);
 assert.equal(await sessions(), 1);
 queue.workshop.push(event('said-1', 'wrote', minutes(0), true, { id: 'said-1' }));
 await json('queue.json', queue);
 await start();
 await until(2);
 await start();
 await delay(1_000);
 await stop();
 const [, one, two] = (await read('prompts')).split('What woke this session');
 assert.equal(await sessions(), 2);
 assert.ok(one.includes(`2 signed up in workshop (workshop.classes.people {"classId":"pottery","changedSince":"${first}"}): new-1, new-2`), one);
 assert.match(one, /1 changed/);
 assert.match(two, /new-3/);
 assert.match(two, /said-1/);
 assert.doesNotMatch(one + two, /old-1|message-1|plain/);
 assert.equal(JSON.parse(await read('starter-wakes.json')).nextWakeAt, next);
});
