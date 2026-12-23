import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { nextWork } from './wakes.mjs';

// One company on the starter's fast clock (fixtures/fast-clock.mjs): Mango's address fails as `failures` says, and Uptime's and
// Oncall's agent doors answer what `doors`, a function of the call and how often it was asked, says.
async function company(t, failures, doors) {
 const root = await mkdtemp(join(tmpdir(), 'starter-alerts-'));
 const put = (name, value, mode = 0o600) => writeFile(join(root, name), typeof value === 'string' ? value : JSON.stringify(value), { mode });
 const read = name => readFile(join(root, name), 'utf8').catch(() => '');
 const handover = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [] };
 const apps = [{ app: 'mango', address: 'https://mango.example/' }, ...doors ? ['uptime', 'oncall'].map(app => ({ app, address: `https://${app}.example/` })) : []];
 await put('starter-wakes.json', { ...nextWork(handover, [], null).next, nextWakeAt: new Date(Date.now() + 86_400_000).toISOString() });
 await put('mango', failures);
 await put('rer.mjs', `const [, , , , tool, , args] = process.argv;
 const seed = tool === 'app.access' && JSON.parse(args).seed;
 console.log(JSON.stringify(seed ? { seed, installation_id: seed + '-id', resource: 'https://' + seed + '.example/mcp', access_token: 'edge-token' }
  : tool === 'read_handover' ? ${JSON.stringify(handover)} : { apps: ${JSON.stringify(apps)} }));`);
 await put('doors.mjs', `const asked = {}, doors = ${doors ?? '() => 404'}, began = Date.now();
 globalThis.fetch = async (url, init) => {
  const { name } = init?.body ? JSON.parse(init.body).params : {};
  const answer = name ? doors(name, asked[name] = (asked[name] ?? 0) + 1, began) : 404;
  return typeof answer === 'number' ? new Response('', { status: answer }) : Response.json({ result: { structuredContent: answer } });
 };`);
 await put('claude', '#!/bin/bash\n{ cat; echo; } >> prompts\n', 0o755);
 await put('starter.json', { folder: root, harness: fileURLToPath(new URL('..', import.meta.url)), node: process.execPath, rer: join(root, 'rer.mjs'),
  agent: { kind: 'claude', bin: join(root, 'claude') }, env: { HOME: root, PATH: process.env.PATH } });
 const starter = spawn(process.execPath, ['--import', fileURLToPath(new URL('fixtures/fast-clock.mjs', import.meta.url)), '--import', join(root, 'doors.mjs'),
  fileURLToPath(new URL('main.mjs', import.meta.url)), join(root, 'starter.json')], { stdio: 'ignore', env: { ...process.env, STAND_IN: join(root, 'mango') } });
 const exited = new Promise(resolve => starter.once('close', resolve));
 t.after(async () => { starter.kill('SIGTERM'); await exited; await rm(root, { recursive: true, force: true }); });
 return { until: async check => { while (!await check()) await delay(50, undefined, { signal: t.signal }); },
  alerts: async () => JSON.parse(await read('starter-events.json') || '{}').alerts ?? [],
  sessions: async () => (await read('prompts')).split('Run one scheduled manager pass').slice(1).map(prompt => /(Tool events|What) woke.*/s.exec(prompt)[0]) };
}

test('a tool that fails for a moment starts no session, one that stays down starts one, told of both, and its recovery starts none', { timeout: 90_000 }, async t => {
 // The first look fails for 21 seconds, and the look after the second one for ten minutes.
 const { until, alerts, sessions } = await company(t, [[0, 21], [2, 600]]);
 await until(async () => (await alerts()).some(({ until }) => until));
 assert.deepEqual(await sessions(), []);
 await until(async () => (await alerts()).length === 2 && (await alerts()).every(({ until }) => until));
 await delay(2_000);
 const [told, ...more] = await sessions();
 assert.deepEqual(more, []);
 assert.match(told, /Tool health changed at mango\.example \(failed, seen since .*no session was started for it.*mango\.example failed, seen .*, over by /);
});

test('an alert or a door’s refusal that is over at the second look starts no session and is told to the next one, and one that stands starts one', { timeout: 90_000 }, async t => {
 const { until, alerts, sessions } = await company(t, [], `(name, times, began) => ({
  'uptime.monitors.list': { items: [{ id: 'shop', enabled: true, current: { state: times === 1 ? 'Failing' : 'Healthy' } }] },
  'uptime.reports.read': { incidents: [{ id: 'incident-1', imported: false, startedAt: began, endedAt: null }] },
  'oncall.alerts.list': times === 1 || times > 9 ? 401 : { data: { alerts: [] } },
  'oncall.incidents.list': { data: times < 4 ? [] : [{ id: 'incident-2', service: 'checkout', state: 'declared', createdAt: new Date(began).toISOString() }] },
 })[name]`);
 await until(async () => (await alerts()).filter(({ until }) => until).length === 2);
 assert.deepEqual(await sessions(), []);
 await until(async () => (await sessions()).length === 2);
 const [specialist, manager] = await sessions();
 assert.match(specialist, /Tool events woke.*"id":"incident-2"/);
 assert.doesNotMatch(specialist, /incident-1/);
 assert.match(manager, /refuses the company’s access, so its events wake nobody: oncall.*the agent door of oncall door_refused, seen .*, over by .*uptime shop check_down, seen .*, over by /);
});
