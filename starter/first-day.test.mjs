import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdir, mkdtemp, readdir, readFile, realpath, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';

test('setup wakes first management, then each outside choice change gets one successful pass', { timeout: 60_000 }, async t => {
 const folder = await realpath(await mkdtemp(join(tmpdir(), 'first-day-')));
 const harness = fileURLToPath(new URL('..', import.meta.url));
 const env = { HOME: folder, PATH: `${dirname(process.execPath)}:/usr/bin:/bin` };
 const settings = join(folder, 'starter.json');
 const pkg = join(folder, 'sandbox/rer/node_modules/@runeditrun/rer');
 const rer = join(pkg, 'global/rer.mjs');
 const agent = join(folder, 'claude');
 const wanted = ['vane', 'pencil', 'happytohelp', 'lamp', 'uptime', 'spool', 'penny'];
 const choose = (project, at = null, requests = []) => {
  const source_url = 'https://github.com/example/' + project;
  const outside = { words: 'Run ' + source_url, source_url, reason: 'Publish status', replaces: 'Old Page' };
  return writeFile(join(folder, 'choices.json'), JSON.stringify({
   wanted: [...wanted.map(listing => ({ listing })), outside], requests,
   wake: at ? [{ reason: 'release', at }, { reason: 'new_work', at }] : [], independent_new_work_at: at, legacy_new_work_at: null,
  }));
 };
 await choose('page-one');
 let service, exited, output = '';
 const stop = async () => {
  if (!service) return;
  service.kill('SIGTERM');
  const status = await exited;
  service = undefined;
  assert.deepEqual(status, [0, null]);
 };
 t.after(async () => {
  try { await stop(); } finally { await rm(folder, { recursive: true, force: true }); }
 });

 // Simulate the registry, Business and provider.
 await mkdir(join(pkg, 'global/update'), { recursive: true });
 const installed = '1.0.0', latest = '1.1.0';
 await writeFile(join(pkg, 'package.json'), JSON.stringify({ version: installed }));
 await writeFile(join(pkg, 'global/update/latest.mjs'), `console.log(${JSON.stringify(latest)})`);
 // The public starter and guarded manager runner work on the same lock.
 await writeFile(rer, `import { appendFileSync, existsSync, readFileSync, writeFileSync } from 'node:fs';
if (process.argv[2] === '--version') {
 appendFileSync('checks', '.');
 console.log(JSON.parse(readFileSync(new URL('../package.json', import.meta.url))).version);
 process.exit(0);
}
const tool = process.argv[4], arg = name => process.argv[process.argv.indexOf(name) + 1];
let body = { apps: [] };
if (tool === 'read_handover') {
 appendFileSync('polls', '.');
 body = { stopped: false, hand_off: [], ...JSON.parse(readFileSync('choices.json', 'utf8')),
  sessions: existsSync('setup-session') ? [{ session: readFileSync('setup-session', 'utf8'), state: 'finished' }] : [] };
 // The queued request closes on the first poll after setup. Only same-turn dispatch can see it.
 if (existsSync('starter-wakes.json')) body.requests = [];
}
if (tool === 'session.report' && arg('--state') === 'started') appendFileSync('starts', '.');
if (tool === 'session.report' && arg('--state') === 'finished') writeFileSync('setup-session', arg('--session'));
console.log(JSON.stringify(body));
`);
 await writeFile(agent, String.raw`#!/usr/bin/env node
const { spawnSync } = require('node:child_process');
const { appendFileSync, existsSync, readFileSync, writeFileSync } = require('node:fs');
if (!existsSync('passes/.lock')) process.exit(2);
const prompt = readFileSync(0, 'utf8');
if (process.argv.includes('--append-system-prompt-file')) {
 appendFileSync('inputs', prompt);
 appendFileSync('turns', 'manager\n');
 if (existsSync('allow-success') || existsSync('broken-hook')) {
  const hook = JSON.parse(process.argv[process.argv.indexOf('--settings') + 1]).hooks.PreToolUse[0].hooks[0].command;
  // A bad hook input and a real denial both block the command. Only the former fails an empty review.
  const input = existsSync('broken-hook') ? '{' : JSON.stringify({tool_name:'Bash', tool_input:{command:'touch pass.env'}});
  const result = spawnSync('/bin/bash', ['-c', hook], { input });
  if (result.status !== 2) process.exit(3);
  writeFileSync(prompt.match(/passes\/[\w-]+\.plan\.json/)[0], '[]');
 } else process.exitCode = 1;
} else {
 const session = prompt.match(/setup-[0-9a-f-]{36}/)[0];
 appendFileSync('turns', 'setup\n');
 process.exitCode = spawnSync(process.execPath, [process.env.RER_STARTER_RER, 'business', 'call', 'session.report',
  '--state', 'finished', '--session', session]).status;
}
`, { mode: 0o700 });
 const configure = releaseIntake => writeFile(settings, JSON.stringify({ folder, harness, agent: { kind: 'claude', bin: agent },
  node: process.execPath, rer, origin: 'https://business.example', env, releaseIntake }), { mode: 0o600 });
 const start = (environment = env, shortPoll = true) => {
  const options = shortPoll ? ['--import', new URL('./fixtures/short-poll.mjs', import.meta.url).href] : [];
  service = spawn(process.execPath, [...options,
   join(harness, 'starter', 'main.mjs'), settings], { env: environment, stdio: ['ignore', 'pipe', 'pipe'] });
  service.stdout.on('data', chunk => { output += chunk; });
  service.stderr.on('data', chunk => { output += chunk; });
  exited = once(service, 'close');
 };
 const read = name => readFile(join(folder, name), 'utf8').catch(error => {
  if (error.code === 'ENOENT') return '';
  throw error;
 });
 const until = async (description, check) => {
  const deadline = Date.now() + 15_000;
  while (!await check()) {
   if (service.exitCode !== null || Date.now() >= deadline) {
    const logs = (await readdir(join(folder, 'passes')).catch(() => [])).filter(name => name.endsWith('.log'));
    const details = await Promise.all(logs.map(name => read(`passes/${name}`)));
    assert.fail(`${description}: ${await read('turns')} ${output}\n${details.join('\n')}`);
   }
   await delay(25, undefined, { signal: t.signal });
  }
 };

 const progress = async () => JSON.parse(await read('starter-wakes.json'));
 const unlocked = async () => !(await readdir(join(folder, 'passes'))).includes('.lock');

 // Immediate intake must hand off to the installer before announcing setup or holding the pass lock.
 await configure('immediate');
 start({ ...env, STARTER_SEALED: '1', CLAUDE_CODE_TMPDIR: folder });
 assert.deepEqual(await exited, [77, null]);
 service = undefined;
 assert.equal((await read('work/rer-update')).trim(), latest);
 assert.equal(await read('starts'), '');
 assert.equal(await read('turns'), '');
 await rm(join(folder, 'work/rer-update'));
 await writeFile(join(folder, 'work/rer-update.result'), 'timestamp refused: registry unavailable');
 const before = (await read('polls')).length;
 start();
 await until('setup waits after refusal', async () => (await read('polls')).length >= before + 3);
 await stop();
 assert.equal(await read('starts'), '');
 assert.equal(await read('turns'), '');
 // Daily Connect and first management use the installed launcher even while a newer one is available.
 const checks = await read('checks');
 await configure('daily');
 const request = { id: 'ad488cab-bfd2-4a7d-a4db-74266107be1c', asked_at: new Date().toISOString(), state: 'open' };
 await choose('page-one', null, [request]);
 start();
 await until('first manager starts', async () => (await read('turns')).includes('manager'));
 assert.equal(await read('checks'), checks);
 assert.ok((await read('inputs')).includes('request ' + request.id));
 assert.match(await read('inputs'), /First management after setup/);
 await until('failed manager unlocks', unlocked);
 const failedPolls = (await read('polls')).length;
 await until('starter keeps polling after failure', async () => (await read('polls')).length >= failedPolls + 2);
 assert.equal((await progress()).firstManagementPending, true);
 await stop();
 assert.equal(await read('turns'), 'setup\nmanager\n');
 // Even if the request has closed, the failed first management pass is still due.
 await choose('page-one');
 await writeFile(join(folder, 'allow-success'), '');
 start();
 await until('first manager retries after restart', async () => (await read('turns')).split('manager').length === 3);
 await until('starter observes manager success', async () => !(await progress()).firstManagementPending);
 await stop();
 const polls = (await read('polls')).length;
 start();
 await until('starter polls after success and restart', async () => (await read('polls')).length >= polls + 4);
 await stop();
 assert.equal(await read('turns'), 'setup\nmanager\nmanager\n');

 // proposal.set can change wanted without a wake. A failed manager must leave that change due across restart.
 const prior = await read('turns');
 const first = await progress();
 await choose('page-two');
 await rm(join(folder, 'allow-success'));
 await writeFile(join(folder, 'broken-hook'), '');
 start();
 await until('replacement starts', async () => (await read('turns')) !== prior);
 await until('failed replacement unlocks', unlocked);
 const failed = (await read('polls')).length;
 await until('starter observes replacement failure', async () => (await read('polls')).length >= failed + 2);
 await stop();
 assert.deepEqual(await progress(), first);

 // Stop after the retry exits, before the next 30-second poll.
 await rm(join(folder, 'broken-hook'));
 await writeFile(join(folder, 'allow-success'), '');
 start(env, false);
 await until('replacement finishes', async () => (await read('turns')) === prior + 'manager\nmanager\n'
  && await unlocked());
 await delay(150);
 await stop();
 const second = await progress();
 assert.notEqual(second.outsideChoices, first.outsideChoices);
 assert.equal(second.dailyAt, first.dailyAt);

 // A setup edit and its independent wake share one pass. A concurrent routine release stays quiet.
 await choose('page-three', new Date().toISOString());
 start();
 await until('replacement and wake acknowledged', async () => (await progress()).outsideChoices !== second.outsideChoices
  && !JSON.parse(await read('starter-events.json')).pending.length);
 await stop();
 const after = (await read('polls')).length;
 start();
 await until('retained work has stayed quiet', async () => (await read('polls')).length >= after + 4);
 await stop();
 assert.equal(await read('turns'), prior + 'manager\nmanager\nmanager\n');
 assert.equal(await read('checks'), checks);
 assert.equal(await read('work/rer-update'), '');
 assert.doesNotMatch(output + await read('inputs') + await read('starter-wakes.json') + await read('starter-events.json'), /github.com\/example|page-two|page-three|Old Page/);
});
