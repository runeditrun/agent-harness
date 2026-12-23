import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { lstat, mkdir, mkdtemp, readFile, realpath, rm, symlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { nextWork } from './wakes.mjs';

const harness = fileURLToPath(new URL('..', import.meta.url));

// One owner's computer: the starter on a finished setup whose next session is due, a Business that keeps session reports,
// and a Claude Code that is signed in while the file signed-in is there and works for as long as the file busy is. With the
// file ended-sign-in it says it is signed in, as the real one does on a sign-in that has ended, and is refused. As the real one, it
// gives the plan's limits only for a sign-in that works. Codex says the same three things in its own way.
// With `homes` the computer is a joined one, whose company has several Claude accounts, each signed in while its home has that file.
async function computer(t, kind = 'claude', homes = []) {
 const root = await realpath(await mkdtemp(join(tmpdir(), 'starter-days-'))), folder = join(root, 'company');
 const settings = join(root, 'starter.json'), installed = join(folder, '.rer-home/data/rer'), version = 'versions/1.0.0-0a1b2c3d', rer = join(installed, version, 'global/rer.mjs'), agent = join(root, kind);
 const handover = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [] };
 await mkdir(join(folder, 'record'), { recursive: true });
 await mkdir(join(installed, version, 'global'), { recursive: true });
 await symlink(version, join(installed, 'current'));
 await writeFile(join(installed, version, 'package.json'), JSON.stringify({ name: '@runeditrun/rer', version: '1.0.0', type: 'module' }));
 await writeFile(join(folder, 'handover.json'), JSON.stringify(handover));
 const accounts = homes.map(name => join(root, name));
 for (const home of accounts) await mkdir(home);
 await writeFile(join(accounts[0] ?? folder, 'signed-in'), '');
 await writeFile(rer, `import { readFileSync, renameSync, writeFileSync } from 'node:fs';
const [, , , , tool, ...args] = process.argv, handover = JSON.parse(readFileSync('handover.json', 'utf8'));
const given = name => args[args.indexOf('--' + name) + 1];
if (tool === 'session.report') {
 const row = { session: given('session'), state: given('state'), words: given('words') };
 // Swapped in whole: the starter and the test read this file while it is written.
 writeFileSync('handover.next.json', JSON.stringify({ ...handover, sessions: [row, ...handover.sessions.filter(kept => kept.session !== row.session)] }));
 renameSync('handover.next.json', 'handover.json');
 console.log(JSON.stringify(row));
} else console.log(JSON.stringify(tool === 'read_handover' ? handover : { apps: [] }));
`);
 await writeFile(agent, `#!/usr/bin/env node
const { appendFileSync, existsSync } = require('node:fs');
const signedIn = existsSync((process.env.CLAUDE_CONFIG_DIR ?? '.') + '/signed-in');
const [, , command, ...rest] = process.argv, said = signedIn || existsSync('ended-sign-in'), say = row => console.log(JSON.stringify(row));
if (['auth', 'login'].includes(command)) {
 if (command === 'auth') say({ loggedIn: said, authMethod: said ? 'claude.ai' : 'none', subscriptionType: said ? 'max' : null, loginExpiresAt: null });
 process.exit(said ? 0 : 1);
}
if (command === 'app-server') {
 process.stdin.on('data', () => say(signedIn ? { id: 1, result: { rateLimits: { primary: null } } } : { id: 1, error: { code: -32603, message: '401' } }));
 return;
}
if (rest.includes('--input-format')) {
 say({ type: 'control_response', response: { subtype: 'success', response: { rate_limits: signedIn ? { limits: [] } : null } } });
 process.exit(0);
}
appendFileSync('runner', process.env.MANAGER_RUNNER_PID + '\\n');
appendFileSync('sessions', (signedIn ? 'worked' : 'refused') + '\\n');
if (!signedIn) {
 if (command === 'exec') console.log('Error: Not logged in.');
 else say({ type: 'assistant', error: 'authentication_failed', message: { content: [{ type: 'text', text: 'Not logged in' }] } });
 process.exit(1);
}
const wait = setInterval(() => existsSync('busy') || clearInterval(wait), 20);
`, { mode: 0o755 });
 await writeFile(settings, JSON.stringify({ desktop: !homes.length, folder, harness, node: process.execPath,
  agent: homes.length ? accounts.map(home => ({ kind, bin: agent, home, model: 'chosen' })) : { kind, bin: agent },
  rer, origin: 'https://business.example', env: { HOME: root, PATH: process.env.PATH } }), { mode: 0o600 });
 const due = (inMs = -1000) => writeFile(join(root, 'starter-wakes.json'),
  JSON.stringify({ ...nextWork(handover, {}, null).next, nextWakeAt: new Date(Date.now() + inMs).toISOString() }), { mode: 0o600 });
 await due();
 let service, exited;
 const start = () => {
  service = spawn(process.execPath, ['--import', new URL('./fixtures/short-poll.mjs', import.meta.url).href,
   fileURLToPath(new URL('main.mjs', import.meta.url)), settings], { stdio: 'ignore' });
  exited = new Promise(resolve => service.once('close', resolve));
 };
 t.after(async () => { service?.kill('SIGTERM'); await exited; await rm(root, { recursive: true, force: true }); });
 const lines = name => readFile(join(folder, name), 'utf8').then(text => text.trim().split('\n'), () => []);
 const until = async (what, check) => {
  for (const deadline = Date.now() + 20_000; !await check();) {
   if (Date.now() >= deadline) assert.fail(what);
   await delay(50, undefined, { signal: t.signal });
  }
 };
 return { folder, accounts, start, due, lines, until, service: () => service, exited: () => exited,
  told: async () => JSON.parse(await readFile(join(folder, 'handover.json'), 'utf8')).sessions };
}

test('a computer that lost power during a session works again, and an installer’s own lock still holds it', { timeout: 60_000 }, async t => {
 const mac = await computer(t), lock = join(mac.folder, 'passes', '.lock');
 await writeFile(join(mac.folder, 'busy'), '');
 mac.start();
 await mac.until('the first session', async () => (await mac.lines('sessions')).length === 1);
 // Power goes: nothing gets to clean up.
 const [runner] = await mac.lines('runner');
 mac.service().kill('SIGKILL');
 await mac.exited();
 process.kill(-Number(runner), 'SIGKILL');
 assert.ok((await lstat(lock)).isDirectory());
 await rm(join(mac.folder, 'busy'));
 mac.start();
 await mac.until('a session after the restart', async () => (await mac.lines('sessions')).length === 2);
 await mac.until('the lock let go', () => lstat(lock).then(() => false, error => error.code === 'ENOENT'));
 // An installer holds the company still with the same folder, and nobody ran under it: it is waited for, not taken.
 await mkdir(lock);
 mac.service().kill('SIGTERM');
 await mac.exited();
 await mac.due();
 mac.start();
 await mac.until('a refused start', async () => /already running/.test((await mac.lines('passes/skipped.log')).at(-1)));
 assert.equal((await mac.lines('sessions')).length, 2);
 await rm(lock, { recursive: true });
 await mac.until('a session once the installer is done', async () => (await mac.lines('sessions')).length === 3);
});

test('a signed-out agent is told to the owner once, and work starts again by itself after they sign in', { timeout: 60_000 }, async t => {
 const mac = await computer(t), rows = async () => (await mac.told()).filter(row => row.session.startsWith('agent-signed-out-'));
 await rm(join(mac.folder, 'signed-in'));
 mac.start();
 await mac.until('the owner told', async () => (await rows()).length === 1);
 assert.equal((await rows())[0].state, 'waiting');
 assert.match((await rows())[0].words, /Claude Code is signed out on this computer.*sign in/);
 // A restart finds the same words still standing: it says nothing new and starts no session that would only be refused.
 mac.service().kill('SIGTERM');
 await mac.exited();
 mac.start();
 await delay(1500, undefined, { signal: t.signal });
 assert.deepEqual([(await rows()).length, (await mac.lines('sessions')).length], [1, 1]);
 mac.service().kill('SIGTERM');
 await mac.exited();
 // The sign-in has ended although Claude Code says somebody is signed in: refused again, and the same words still stand.
 await writeFile(join(mac.folder, 'ended-sign-in'), '');
 mac.start();
 await mac.until('a second refusal', async () => (await mac.lines('sessions')).length === 2);
 await delay(1500, undefined, { signal: t.signal });
 assert.deepEqual((await rows()).map(row => row.state), ['waiting']);
 mac.service().kill('SIGTERM');
 await mac.exited();
 await writeFile(join(mac.folder, 'signed-in'), '');
 mac.start();
 await mac.until('work again', async () => (await mac.lines('sessions')).at(-1) === 'worked');
 await mac.until('the owner told that work goes on', async () => (await rows())[0].state === 'finished');
 assert.equal((await rows()).length, 1);
});

test('one signed-out account of several stops nothing, and with none left the owner is told once and work starts again by itself', { timeout: 60_000 }, async t => {
 const mac = await computer(t, 'claude', ['one', 'two']), [one, two] = mac.accounts.map(home => join(home, 'signed-in'));
 const asked = async () => (await mac.told()).filter(row => row.session.startsWith('agent-signed-out-'));
 const restart = async () => {
  mac.service().kill('SIGTERM');
  await mac.exited();
  mac.start();
 };
 // The first account is signed out, the second works.
 await rm(one);
 await writeFile(two, '');
 mac.start();
 await mac.until('a session on the other account', async () => (await mac.lines('sessions')).join() === 'refused,worked');
 await delay(1500, undefined, { signal: t.signal });
 assert.deepEqual(await asked(), []);
 await rm(two);
 await mac.due();
 await restart();
 await mac.until('the owner told', async () => (await asked()).length === 1);
 assert.match((await asked())[0].words, /Every AI account.*signed out on this computer.*Sign in to one/);
 // Told a while ago, and no session starts only to be refused.
 const handover = JSON.parse(await readFile(join(mac.folder, 'handover.json'), 'utf8'));
 handover.sessions.find(row => row.session.startsWith('agent-signed-out-')).session = 'agent-signed-out-' + (Math.round(Date.now() / 1000) - 3600);
 mac.service().kill('SIGTERM');
 await mac.exited();
 await writeFile(join(mac.folder, 'handover.json'), JSON.stringify(handover));
 mac.start();
 await delay(1500, undefined, { signal: t.signal });
 assert.deepEqual([(await asked()).map(row => row.state), (await mac.lines('sessions')).length], [['waiting'], 4]);
 await writeFile(two, '');
 await restart();
 await mac.until('work again', async () => (await mac.lines('sessions')).at(-1) === 'worked');
 assert.deepEqual((await asked()).map(row => row.state), ['finished']);
});

for (const kind of ['claude', 'codex']) {
 test(`an owner who signed ${kind} in again is no longer asked to, with no session and nothing due, and a sign-in that failed changes nothing`, { timeout: 60_000 }, async t => {
  const mac = await computer(t, kind), asked = async () => (await mac.told()).filter(row => row.session.startsWith('agent-signed-out-')).map(row => row.state);
  const restart = async () => {
   mac.service().kill('SIGTERM');
   await mac.exited();
   mac.start();
  };
  await rm(join(mac.folder, 'signed-in'));
  mac.start();
  await mac.until('the owner asked', async () => (await asked()).length === 1);
  // Asked an hour ago, and what was due then is no longer.
  const handover = JSON.parse(await readFile(join(mac.folder, 'handover.json'), 'utf8'));
  handover.sessions[0].session = 'agent-signed-out-' + (Math.round(Date.now() / 1000) - 3600);
  mac.service().kill('SIGTERM');
  await mac.exited();
  await writeFile(join(mac.folder, 'handover.json'), JSON.stringify(handover));
  await mac.due(86_400_000);
  await writeFile(join(mac.folder, 'ended-sign-in'), '');
  mac.start();
  await delay(1500, undefined, { signal: t.signal });
  assert.deepEqual(await asked(), ['waiting']);
  await writeFile(join(mac.folder, 'signed-in'), '');
  await restart();
  await mac.until('the owner no longer asked', async () => (await asked())[0] === 'finished');
  assert.equal((await mac.lines('sessions')).length, 1);
 });
}
