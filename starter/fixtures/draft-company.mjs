import assert from 'node:assert/strict';
import { execFile, spawn } from 'node:child_process';
import { mkdir, mkdtemp, readdir, readFile, realpath, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { promisify } from 'node:util';
import { nextWork } from '../wakes.mjs';
import { businessFixture, rer } from './business.mjs';
import { admission, nativeDraftDoor } from './native-draft-door.mjs';

export async function draftCompany(t) {
 const root = await realpath(await mkdtemp(join(tmpdir(), 'starter-support-')));
 const harness = fileURLToPath(new URL('../..', import.meta.url));
 const lock = join(root, 'passes', '.lock');
 const settingsFolder = 'creds/rer-business';
 const settings = join(settingsFolder, 'starter.json');
 const env = { HOME: root, PATH: process.env.PATH };
 const handover = { stopped: false, wake: [], sessions: [], hand_off: [], wanted: [] };
 const business = await businessFixture(t, root, handover);
 const door = await nativeDraftDoor(t);
 const read = name => readFile(join(root, name), 'utf8');
 const json = async name => JSON.parse(await read(name));
 const write = (name, value) => writeFile(join(root, name), JSON.stringify(value), { mode: 0o600 });
 await mkdir(join(root, 'passes'));
 await mkdir(join(root, settingsFolder), { recursive: true });
 await write('passes/native-draft-grant.json', door.grant);
 await write(join(settingsFolder, 'starter-wakes.json'), nextWork(handover, {}, null).next);
 // Only the synthetic native origin is rewritten. The real rer CLI speaks to its paired loopback Business.
 const preload = join(root, 'fixture-network.mjs');
 await writeFile(preload, `const realFetch = globalThis.fetch;
globalThis.fetch = (target, init) => {
 const url = new URL(target);
 if (url.origin === ${JSON.stringify(admission.origin)} && init?.redirect === 'error')
  return realFetch(${JSON.stringify(door.origin)} + url.pathname + url.search, init);
 if (url.origin === ${JSON.stringify(business.origin)}) return realFetch(target, init);
 throw Error('Unexpected fixture destination');
};`);
 const provider = join(root, 'provider');
 const stub = await readFile(new URL('draft-provider.cjs', import.meta.url), 'utf8');
 await writeFile(provider, `#!${process.execPath}\n${stub}`, { mode: 0o700 });
 await write(settings, { folder: root, harness, node: process.execPath, rer, origin: business.origin,
  agent: { kind: 'claude', bin: provider }, specialists: { happytohelp: admission },
  env: { ...env, RER_BUSINESS_STATE_DIR: business.directory, NODE_OPTIONS: '--import=' + pathToFileURL(preload).href } });

 let service, exited, output = '';
 function start(short = true) {
  const options = short ? ['--import', new URL('short-poll.mjs', import.meta.url).href] : [];
  service = spawn(process.execPath, [...options, join(harness, 'starter/main.mjs'), join(root, settings)], { env, stdio: ['ignore', 'pipe', 'pipe'] });
  service.stdout.on('data', b => { output += b; });
  service.stderr.on('data', b => { output += b; });
  exited = new Promise(resolve => service.once('close', resolve));
 }
 async function stop() {
  service?.kill('SIGTERM');
  if (exited) assert.equal(await exited, 0);
 }
 t.after(async () => { try { await stop(); } finally { await rm(root, { recursive: true, force: true }); } });
 async function until(label, check, limit = 12_000) {
  const deadline = performance.now() + limit;
  while (!await check().catch(error => { if (error.code !== 'ENOENT') throw error; })) {
   assert.deepEqual(door.errors, []);
   assert.equal(service.exitCode, null, output);
   assert.ok(performance.now() < deadline, label + '\n' + output);
   await delay(40, undefined, { signal: t.signal });
  }
 }
 const polls = mode => business.calls.filter(row => row.mode === mode && row.tool === 'read_handover').length;
 const attempts = mode => door.attempts.filter(row => row.mode === mode);
 const work = (...args) => promisify(execFile)(process.execPath, ['pack/starter/specialist-work.mjs', ...args], { cwd: root, env });
 const signalSupport = at => write('support-queue.json', { tool: 'happytohelp', open_count: 1, source_utc: at });
 const rows = async () => {
  const folder = 'passes/specialist-work';
  const files = await readdir(join(root, folder)).catch(error => { if (error.code === 'ENOENT') return []; throw error; });
  return Promise.all(files.filter(name => /^[a-f0-9]{64}\.json$/.test(name)).map(name => json(join(folder, name))));
 };
 const prompts = async () => (await read('provider.jsonl').catch(error => {
  if (error.code !== 'ENOENT') throw error;
  return '';
 })).split('\n').filter(Boolean).map(line => JSON.parse(line));
 const specialists = async () => (await prompts()).filter(row => row.prompt.includes('scheduled specialist pass'));
 const wakes = () => json(join(settingsFolder, 'starter-wakes.json'));
 return { root, harness, lock, handover, business, door, json, start, stop, until, polls, attempts, work, signalSupport, rows, prompts, specialists, wakes };
}
