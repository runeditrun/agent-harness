import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { chmod, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { businessFixture, rer } from './fixtures/business.mjs';
import { running } from './fixtures/running.mjs';
import { harnessWatch } from './install.mjs';
import { nextWork } from './wakes.mjs';

test('Pause lets a session finish and starts none, one session takes up what came once the owner resumes, and Stop wins over Pause', { timeout: 60_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'paused-starter-')), harness = fileURLToPath(new URL('..', import.meta.url));
 const write = (name, text) => writeFile(join(root, name), text, { mode: 0o600 });
 const read = name => readFile(join(root, name), 'utf8').catch(() => '');
 const now = Date.now(), wake = [], sessions = [], handover = { wake, sessions, wanted: [], hand_off: [] };
 const business = await businessFixture(t, root, handover), reports = [];
 business.report = row => {
  reports.push(row);
  const saved = { session: row.session, state: row.state, report: String(reports.length), reported_at: new Date().toISOString() };
  sessions.splice(0, sessions.length, saved, ...sessions.filter(({ session }) => session !== row.session));
  return { structuredContent: saved };
 };
 await write('starter-wakes.json', JSON.stringify(running(nextWork(handover, [], null, now).next, now)));
 await write('starter-events.json', JSON.stringify({ seen: {}, pending: [] }));
 await write('starter-install.json', JSON.stringify({ acknowledged: [(await harnessWatch(harness)()).id] }));
 // The agent reports that it works, and ends once the file go is there.
 await write('claude', `#!/bin/bash
case "$*" in *stream-json*) ;; *) exit 0 ;; esac
echo "$RER_SESSION" >> agents; cat > "prompt-$RER_SESSION"
"$RER_STARTER_NODE" "$RER_STARTER_RER" business call session.report --session "$RER_SESSION" --state working --words "At work." --json > /dev/null
until [ -e go ]; do sleep 0.05; done
echo '{"type":"result","subtype":"success","is_error":false,"result":"done"}'
`);
 await chmod(join(root, 'claude'), 0o700);
 const env = { HOME: root, PATH: '/usr/bin:/bin', RER_BUSINESS_STATE_DIR: business.directory };
 await write('starter.json', JSON.stringify({ folder: root, harness, node: process.execPath, rer, env, agent: { kind: 'claude', bin: join(root, 'claude') }, origin: business.origin }));
 const service = spawn(process.execPath, ['--import', new URL('./fixtures/short-poll.mjs', import.meta.url).href, join(harness, 'starter', 'main.mjs'), join(root, 'starter.json')], { env, stdio: ['ignore', 'pipe', 'pipe'] });
 let output = '';
 for (const stream of [service.stdout, service.stderr]) stream.on('data', chunk => { output += chunk; });
 const exited = once(service, 'close');
 t.after(async () => { service.kill('SIGTERM'); await exited; await rm(root, { recursive: true, force: true }); });
 const until = async (what, check) => {
  for (const end = Date.now() + 15_000; !await check(); await delay(25)) assert.ok(Date.now() < end && service.exitCode === null, `no ${what}: ${output}`);
 };
 const agents = async () => (await read('agents')).split('\n').filter(Boolean);
 const polls = () => business.calls.filter(({ tool }) => tool === 'read_handover').length;
 const more = async count => { const from = polls(); await until(`${count} more polls`, () => polls() >= from + count); };
 const pause = { stopped: null, starts_paused: { since: new Date().toISOString(), says: 'The owner paused new agent sessions.' } };

 wake.push({ reason: 'owner_answer', at: new Date().toISOString() });
 await until('session', async () => reports.length === 1);
 business.says = pause;
 await more(3);
 assert.equal(reports.length, 1, 'the session at work goes on');
 await write('go', '');
 await until('close of the session', () => reports.length === 2);
 assert.deepEqual([reports[1].session, reports[1].state], [reports[0].session, 'finished']);
 await until('settled wake', async () => !JSON.parse(await read('starter-events.json')).pending.length);

 wake.splice(0, 1, { reason: 'owner_answer', at: new Date().toISOString() });
 await more(6);
 assert.equal((await agents()).length, 1, 'nothing starts while paused');
 assert.doesNotMatch(output, /could not complete a check/);
 assert.equal(output.match(/paused/gi)?.length, 1, output);

 business.says = undefined;
 await until('session after Resume', () => reports.length === 4);
 await more(6);
 const ran = await agents();
 assert.equal(ran.length, 2, 'one session takes up what came');
 assert.match(await read('prompt-' + ran[1]), /What woke this session: .*owner_answer/);

 // Neither says that work may start.
 for (const says of [{ ...pause, stopped: true }, { stopped: null }]) {
  business.says = says;
  wake.splice(0, 1, { reason: 'owner_answer', at: new Date().toISOString() });
  if (says.stopped) await until('Stop', async () => JSON.parse(await read('starter-wakes.json')).paused);
  else await until('refusal', () => /could not complete a check/.test(output));
  assert.equal((await agents()).length, 2);
 }
});
