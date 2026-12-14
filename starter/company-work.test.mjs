import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdir, mkdtemp, readFile, realpath, rename, rm, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { nextWork } from './wakes.mjs';

// Only the provider and Business transport are simulated. Leave each tool at a barrier so
// a serialized runner cannot pass by eventually delivering the same set of assignments.
const provider = String.raw`#!/usr/bin/env node
const { appendFileSync, existsSync, readFileSync, writeFileSync } = require('node:fs');
const { spawnSync } = require('node:child_process');
const brief = readFileSync(0, 'utf8');
const plan = brief.match(/passes\/[\w-]+\.plan\.json/)?.[0];
const handover = JSON.parse(readFileSync('business.json'));
if (!existsSync('passes/.lock') || handover.stopped) process.exit(2);
if (plan) {
 appendFileSync('managers', '.');
 const books = (existsSync('record') ? 'record' : 'operations') + '/tools/';
 appendFileSync(books + 'orders.md', ' Checked.');
 const all = handover.wanted.map(({listing}) => ({tool:listing, work:'move', step:'stage'}));
 const {steps, pause} = existsSync('passes/company-work.json') ? JSON.parse(readFileSync('passes/company-work.json')) : {steps:{}};
 if (handover.jobs?.[0]?.pages) {
   const step = handover.jobs[0].pages.find(id => !steps['orders/import/' + id]) ?? 'missing';
   const row = {tool:'orders', work:'import', step};
   const last = steps['orders/import/missing'];
   if (last) row.resume = last.attempt;
   const review = pause && !existsSync('retry');
   if (review) appendFileSync('holds', 'Waiting for the missing page.\n');
   writeFileSync(plan, JSON.stringify(review ? [] : [row]));
   process.exit(0);
 }
 const held = steps['support/move/stage'];
 if (held?.state === 'blocked') {
   writeFileSync(books + 'support.md', 'No write occurred. Stage from the corrected source path.');
   writeFileSync('first-attempt', held.attempt);
   all.find(row => row.tool === 'support').resume = held.attempt;
 } else if (held?.state === 'owner' && !steps['support/move/compare']) {
   writeFileSync(books + 'support.md', 'No write occurred. The switch still waits. Compare the existing export read-only.');
   const replacement = {tool:'support', work:'move', step:'compare', resume:held.attempt};
   all.push({...replacement, step:'stale', resume:readFileSync('first-attempt','utf8')}, replacement);
 }
 if (handover.decision_answers) all.find(row => row.tool === 'billing').resume = steps['billing/move/stage'].attempt;
 if (steps['orders/move/stage']) all.push({tool:'orders', work:'move', step:'verify'});
 if (existsSync('follow-up')) {
   const next = {tool:'page', work:'move', step:'preview'};
   all.push(next, next, {...next, step:'check'});
   all.push({tool:'status', work:'move', step:'renamed'});
   if (!handover.decision_answers) all.push({tool:'billing', work:'move', step:'renamed'});
 }
 if (handover.jobs) all.unshift({tool:'orders', work:'review', step:'inspect'});
 writeFileSync(plan, JSON.stringify([...all, all[0]]));
} else {
 const {tool, work, step, resume} = JSON.parse(brief.match(/Assignment IDs .*?: (\{.*\})/)[1]);
 const output = brief.match(/passes\/helper-[a-f0-9]+\.result\.json/)[0];
 if (work === 'import') {
   appendFileSync('starts', [tool, work, step].join('/') + '\n');
   writeFileSync(output, JSON.stringify({state:step === 'missing' ? 'blocked' : 'advanced'}));
   process.exit(0);
 }
 const hook = process.argv.includes('--settings')
   ? JSON.parse(process.argv[process.argv.indexOf('--settings')+1]).hooks.PreToolUse[0].hooks[0].command
   : JSON.parse(process.argv.find(a => a.startsWith('hooks.')).match(/command\s*=\s*(".*")/)[1]);
 const check = command => spawnSync('/bin/bash', ['-c',hook], {
   input: JSON.stringify({tool_name:'Bash',tool_input:{command}})
 }).status;
 if (check('pwd') !== 0 || check('rer business call session.report --state working') !== 2) process.exit(3);
 appendFileSync('starts', [tool, work, step].join('/') + '\n');
 if (work === 'review') {
   writeFileSync('active', String(process.pid));
   setInterval(() => {}, 1000);
 } else {
   const finish = () => {
    if (!existsSync('proceed')) return setTimeout(finish, 25);
    if (tool === 'orders' || tool === 'status') appendFileSync('effects', tool + '/' + step + '\n');
    if (tool === 'status') process.exit(1); // lost reply after a write
    const state = tool === 'orders' && step === 'stage' ? 'advanced' :
     tool === 'billing' && !handover.decision_answers ? 'owner' : tool === 'support' && step === 'stage' ?
     (resume ? 'owner' : 'blocked') : 'done';
    writeFileSync(output, JSON.stringify({state}));
   };
   finish();
 }
}
`;

async function company(t, desktop) {
 const folder = await realpath(await mkdtemp(join(tmpdir(), 'company-work-')));
 const path = name => join(folder, name);
 const read = name => readFile(path(name), 'utf8');
 const write = (name, value) => writeFile(path(name), value, { mode: 0o600 });
 const json = async name => JSON.parse(await read(name));
 const handover = { stopped: false, sessions: [], wanted: ['orders','status','billing','support','page'].map(listing => ({listing})) };
 const update = async () => {
  await write('new', JSON.stringify(handover));
  await rename(path('new'), path('business.json'));
 };
 const dailyAt = Date.now() - 60_000;
 await write('starter-wakes.json', JSON.stringify(nextWork(handover, {}, null, dailyAt).next));
 const record = desktop ? 'record' : 'operations';
 await mkdir(path(record + '/tools'), { recursive: true });
 await write(record + '/tools/orders.md', 'Orders still need a private staging check before the move.');
 const harness = fileURLToPath(new URL('..', import.meta.url));
 const root = desktop ? '.rer-home/data/rer/versions/1.0.0-12345678' : 'sandbox/rer/node_modules/@runeditrun/rer';
 const rer = path(root + '/global/rer.mjs');
 await mkdir(join(dirname(rer), 'update'), { recursive: true });
 if (desktop) {
  const { symlink } = await import('node:fs/promises');
  await symlink('versions/1.0.0-12345678', path('.rer-home/data/rer/current'));
 }
 await write(root + '/package.json', JSON.stringify({ name: '@runeditrun/rer', version: '1.0.0' }));
 await write(root + '/global/update/latest.mjs', `import { appendFileSync } from 'node:fs';
  appendFileSync('checked','.');
  console.log('1.1.0');`);
 await writeFile(rer, `import { appendFileSync, readFileSync } from 'node:fs';
 if (process.argv[2] === '--version') console.log('1.0.0');
 else if (process.argv[4] === 'read_handover') {
  appendFileSync('polls','.');
  console.log(readFileSync('business.json','utf8'));
 } else console.log('{"apps":[]}');`);
 const kind = desktop ? 'claude' : 'codex';
 await writeFile(path(kind), provider, { mode: 0o700 });
 await write('starter.json', JSON.stringify({ folder, harness, node: process.execPath, rer, desktop,
  agent: { kind, bin: path(kind) }, env: { HOME: folder, PATH: dirname(process.execPath) + ':/usr/bin:/bin' } }));
 let service, exited;
 const start = () => {
  service = spawn(process.execPath, ['--import', new URL('fixtures/short-poll.mjs', import.meta.url).href,
   join(harness, 'starter/main.mjs'), path('starter.json')], {
    env: { ...process.env, STARTER_SEALED: '1', CLAUDE_CODE_TMPDIR: folder }, stdio: 'inherit',
   });
  exited = once(service,'close');
 };
 const stop = async () => {
  service.kill('SIGTERM');
  assert.deepEqual(await exited, [0,null]);
 };
 t.after(async () => {
  if (service?.exitCode === null) await stop();
  await rm(folder, { recursive: true, force: true });
 });
 const until = async callback => {
  while (!await callback().catch(e => { if (e.code !== 'ENOENT') throw e; })) {
   assert.equal(service.exitCode, null);
   await delay(40, undefined, { signal: t.signal });
  }
 };
 const starts = async () => (await read('starts')).trim().split('\n');
 const settled = async () => {
  await until(async () => (await json('starter-wakes.json')).company?.result === (await json('passes/company-work.json')).revision);
  const count = (await read('polls')).length;
  await until(async () => (await read('polls')).length >= count + 3);
  assert.equal((await json('starter-wakes.json')).dailyAt, dailyAt);
 };
 return {path, read, write, json, handover, update, record, start, stop, until, starts, settled};
}

for (const desktop of [false, true]) test(`${desktop ? 'Desktop' : 'Managed'} reconciles five tools, runs on progress and rests until new work`,
 { timeout: 60_000 }, async t => {
 const {path, read, write, json, handover, update, record, start, stop, until, starts, settled} = await company(t, desktop);
 await update();
 start();
 await until(async () => (await starts()).length >= 5);
 assert.equal(new Set(await starts()).size, 5);
 await write('proceed', '');
 await until(async () => (await starts()).includes('orders/move/verify'));
 await settled();
 const corrected = (await json('passes/company-work.json')).steps;
 assert.deepEqual((await starts()).filter(id => id.startsWith('support/')),
  ['support/move/stage','support/move/stage','support/move/compare']);
 assert.notEqual(corrected['support/move/stage'].attempt, await read('first-attempt'));
 assert.equal(corrected['support/move/compare'].state, 'done');
 assert.equal(corrected['support/move/compare'].business, corrected['support/move/stage'].business);
 assert.equal((await read('managers')).length, 4);
 assert.deepEqual((await read('effects')).trim().split('\n').sort(), ['orders/stage','orders/verify','status/stage']);
 await stop();
 await assert.rejects(stat(path('checked')), { code:'ENOENT' });
 await assert.rejects(stat(path('work/rer-update')), { code:'ENOENT' });
 // Upgrade an idle installation. The old runner finished stage, silently dropped preview,
 // and acknowledged every result. Only that unattempted plan can wake this manager.
 const snapshot = await json('starter-wakes.json');
 delete snapshot.company.reviewed;
 await write('starter-wakes.json', JSON.stringify(snapshot));
 const { steps, revision, plan } = await json('passes/company-work.json');
 for (const row of Object.values(steps)) delete row.business;
 await write('passes/company-work.json', JSON.stringify({ steps, revision }));
 const follow = { tool:'page', work:'move', step:'preview' };
 await write('passes/' + plan, JSON.stringify([follow]));
 await write('follow-up', '');
 start();
 await until(async () => (await starts()).includes('page/move/check'));
 await settled();
 await stop();
 const results = await json('passes/company-work.json');
 assert.equal(results.steps['page/move/preview'].state, 'done');
 assert.equal(results.steps['page/move/check'].state, 'done');
 assert.ok(results.skipped.some(row => row.key === 'billing/move/renamed' && row.reason));
 assert.ok(results.skipped.some(row => row.key === 'status/move/renamed' && row.reason));
 assert.deepEqual((await starts()).slice(8), ['page/move/preview','page/move/check']);
 assert.equal((await read('managers')).length, 7);
 start();
 await settled();
 await stop();
 assert.equal((await read('managers')).length, 7);
 // An owner answer resumes the tool immediately, without taking the newer launcher between daily passes.
 handover.decision_answers = [{id: 1, answer: 'yes', answered_by: {id: 'owner'}}];
 handover.wake = [{reason:'owner_answer', at:new Date().toISOString()}];
 await update();
 start();
 await until(async () => (await json('passes/company-work.json')).steps['billing/move/stage'].state === 'done');
 await settled();
 assert.equal((await starts()).filter(id => id.startsWith('billing/')).length, 2);
 await assert.rejects(stat(path('checked')), { code:'ENOENT' });
 await assert.rejects(stat(path('work/rer-update')), { code:'ENOENT' });
 const before = await read('effects');
 const quiet = await read('managers');
 await write(record + '/tools/orders.md', 'The destination now has an authorised read connection.');
 await until(async () => (await read('managers')).length > quiet.length);
 await settled();
 handover.jobs = [{today:{tool:'orders'}, change:'Inspect the new intake'}];
 await update();
 await until(() => stat(path('active')));
 handover.stopped = true;
 await update();
 await until(async () => (await json('starter-wakes.json')).paused);
 const pid = Number(await read('active'));
 assert.throws(() => process.kill(pid, 0), { code:'ESRCH' });
 await assert.rejects(stat(path('passes/.lock')), {code:'ENOENT'});
 handover.stopped = false;
 await update();
 await until(async () => !(await json('starter-wakes.json')).paused);
 await settled();
 const runs = await starts();
 assert.equal(runs.filter(id => id === 'orders/review/inspect').length, 1);
 assert.equal(runs.filter(id => id.startsWith('support/')).length, 3);
 assert.equal(await read('effects'), before);
 assert.equal((await json('passes/company-work.json')).steps['orders/review/inspect'].state, 'interrupted');
});

test('a long import keeps advancing on one job and repeated holds come to rest across restart',
 { timeout: 60_000 }, async t => {
 const {path, read, write, json, handover, update, start, stop, until, starts, settled} = await company(t, false);
 const pages = Array.from({length:10}, (_, i) => 'page-' + i);
 handover.jobs = [{pages}];
 await update();
 start();
 await until(() => stat(path('holds')));
 await settled();
 const runs = await starts();
 assert.deepEqual(runs.slice(0, pages.length), pages.map(id => 'orders/import/' + id));
 const holds = runs.slice(pages.length);
 assert.ok(holds.length > 1 && holds.every(id => id === 'orders/import/missing'));
 await stop();
 start();
 await settled();
 assert.equal((await read('holds')).trim().split('\n').length, 1);
 assert.deepEqual(await starts(), runs);
 // Resume wakes the manager, which submits the exact held attempt again.
 const managers = await read('managers');
 await write('retry', '');
 handover.stopped = true;
 await update();
 await until(async () => (await json('starter-wakes.json')).paused);
 handover.stopped = false;
 await update();
 await until(async () => !(await json('starter-wakes.json')).paused);
 await settled();
 assert.equal((await read('managers')).length, managers.length + 1);
 assert.deepEqual(await starts(), runs);
});
