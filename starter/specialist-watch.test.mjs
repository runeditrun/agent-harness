import assert from 'node:assert/strict';
import { execFile, spawn } from 'node:child_process';
import { mkdir, mkdtemp, readdir, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import { nextWork } from './wakes.mjs';

test('a watched outage and alert dispatch their own read roles while private writes remain outstanding', { timeout: 40_000 }, async t => {
 const root = await mkdtemp(join(tmpdir(), 'specialist-watches-'));
 const harness = fileURLToPath(new URL('..', import.meta.url));
 const script = name => new URL('./' + name, import.meta.url);
 const preload = script('fixtures/specialist-watch.mjs').href;
 const settingsFolder = 'creds/rer-business';
 const settings = join(settingsFolder, 'starter.json');
 const at = Date.now() - 1500;
 const json = (name, value) => writeFile(join(root, name), JSON.stringify(value), { mode: 0o600 });
 const business = { stopped: false, wake: [], hand_off: [], wanted: [], sessions: [] };
 const seeds = ['lamp', 'spool', 'uptime', 'oncall'];
 const admissions = Object.fromEntries(seeds.map(seed => [seed, { installationId: seed + '-install',
  origin: 'https://' + seed + '.example', issuer: 'https://business.example' }]));
 admissions.spool.operation = 'spool.proposals.create';
 admissions.lamp.operation = 'lamp.incidents.draft';
 await mkdir(join(root, settingsFolder), { recursive: true });
 await json(settings, { folder: root, harness, node: process.execPath, rer: join(root, 'rer.mjs'),
  agent: { kind: 'claude', bin: join(root, 'provider') }, specialists: admissions,
  env: { HOME: root, PATH: process.env.PATH, SYNTHETIC_EVENT_TIME: String(at), NODE_OPTIONS: '--import=' + preload } });
 await json(join(settingsFolder, 'starter-wakes.json'), nextWork(business, {}, null).next);
 await json('tool-watch.json', Object.fromEntries(['uptime', 'oncall'].map(seed => [seed, {
  installation_id: admissions[seed].installationId, origin: admissions[seed].origin, after: new Date(at - 1000).toISOString(),
 }])));
 await writeFile(join(root, 'rer.mjs'), `
 import { appendFileSync } from 'node:fs';
 const tool = process.argv[4];
 if (tool === 'app.access') {
  const { seed, installation_id, scopes } = JSON.parse(process.argv[6]);
  const scope = { lamp:'lamp:draft', spool:'spool:propose', uptime:'uptime:read', oncall:'incidents:read' }[seed];
  if (!scope || scopes.join() !== scope || installation_id !== seed + '-install') process.exit(1);
  appendFileSync('reads', seed + '\\n');
  console.log(JSON.stringify({ seed, installation_id, resource:'https://' + seed + '.example/mcp', access_token:'fixture-watch' }));
 } else console.log(JSON.stringify(tool === 'read_handover' ? ${JSON.stringify(business)} : { apps: [] }));
 `);
 await writeFile(join(root, 'provider'), '#!/bin/sh\ncat >> prompts\nnode pack/starter/specialist-work.mjs finish\n', { mode: 0o700 });
 await promisify(execFile)(process.execPath, [fileURLToPath(script('specialist-work.mjs')), 'queue', 'spool',
  new Date(at - 1000).toISOString()], { cwd: root });
 const env = { ...process.env, SYNTHETIC_EVENT_TIME: String(at) };
 const service = spawn(process.execPath, ['--import', script('fixtures/short-poll.mjs').href, '--import', preload,
  fileURLToPath(script('main.mjs')), join(root, settings)], { env, stdio: 'ignore' });
 const exited = new Promise(resolve => service.once('close', resolve));
 t.after(async () => { service.kill('SIGTERM'); await exited; await rm(root, { recursive: true, force: true }); });
 const dir = join(root, 'passes/specialist-work');
 for (;;) {
  const files = (await readdir(dir)).filter(name => name.endsWith('.json'));
  const rows = await Promise.all(files.map(async name => JSON.parse(await readFile(join(dir, name), 'utf8'))));
  const finished = rows.filter(item => item.finished).map(item => item.seed).sort();
  const access = await readFile(join(root, 'reads'), 'utf8').catch(() => '');
  if (finished.length === 2 && seeds.every(seed => access.split('\n').includes(seed))) {
   assert.deepEqual(finished, ['oncall', 'uptime']);
   assert.deepEqual(rows.filter(row => !row.finished).map(row => row.seed).sort(), ['lamp', 'spool']);
   const prompt = await readFile(join(root, 'prompts'), 'utf8');
   assert.doesNotMatch(prompt + JSON.stringify(rows), /synthetic-monitor|synthetic-incident|synthetic-alert|fixture-watch/);
   for (const seed of seeds) {
    const role = await readFile(join(harness, 'roles/specialists/' + seed + '.md'), 'utf8');
    assert.equal(prompt.includes(role.trimEnd()), finished.includes(seed));
   }
   assert.equal(prompt.match(/Active observations for this wake: 1/g)?.length, 2);
   break;
  }
  await delay(60, undefined, { signal: t.signal });
 }
});

test('manual queue writes follow the installed company selection', async t => {
 const root = await mkdtemp(join(tmpdir(), 'specialist-queue-'));
 t.after(() => rm(root, { recursive: true, force: true }));
 const installed = join(root, 'creds/rer-business');
 const settings = join(installed, 'starter.json');
 const other = join(root, 'provider-settings.json');
 const work = join(root, 'passes/specialist-work');
 const script = fileURLToPath(new URL('specialist-work.mjs', import.meta.url));
 const at = new Date().toISOString();
 const write = (file, value) => writeFile(file, JSON.stringify({ folder: root, ...value }), { mode: 0o600 });
 const queue = seed => promisify(execFile)(process.execPath, [script, 'queue', seed, at], {
  cwd: root, env: { ...process.env, RER_STARTER_SETTINGS: other },
 });
 const refused = async () => {
  await Promise.all(['happytohelp', 'spool', 'lamp', 'uptime', 'oncall'].map(seed => assert.rejects(queue(seed), { code: 1 })));
  await assert.rejects(readdir(work), { code: 'ENOENT' });
 };
 await mkdir(installed, { recursive: true });
 await write(other, { specialists: {} });
 await refused();
 await write(settings, { happyToHelpRelease: { origin: 'https://help.example' } });
 await refused();
 const happytohelp = { draftWork: {} };
 await write(settings, { specialists: { happytohelp } });
 await refused();
 const spool = { operation: 'spool.issues.update', issuer: 'https://business.example', origin: 'https://spool.example',
  installationId: 'spool-install', businessId: 'business', sponsorId: 'sponsor', project: 'project' };
 await write(settings, { specialists: { happytohelp, spool } });
 await queue('spool');
 await assert.rejects(queue('lamp'), { code: 1 });
 await write(settings, { specialists: {} });
 await queue('lamp');
 await queue('lamp');
 const rows = await Promise.all((await readdir(work)).map(async file => JSON.parse(await readFile(join(work, file), 'utf8'))));
 assert.deepEqual(rows.map(row => row.seed).sort(), ['lamp', 'spool']);
 assert.ok(rows.find(row => row.seed === 'spool').source);
});
