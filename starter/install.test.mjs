import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { appendFile, chmod, cp, mkdir, mkdtemp, readdir, readFile, realpath, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join, relative } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { harnessWatch, installReason } from './install.mjs';
import { chosenReason, nextWork } from './wakes.mjs';
import { running } from './fixtures/running.mjs';


// A set-up company on this loop whose pack is a plain copy of this one, at the Business and model edges only. snap seeds
// its starter-wakes.json from a time (default: on this loop, its next chosen session a day away).
async function company(t, snap) {
 const root = await realpath(await mkdtemp(join(tmpdir(), 'install-wake-')));
 const source = fileURLToPath(new URL('..', import.meta.url));
 // The installed pack: a plain copy, with no checkout, so the starter can only know it by what it holds.
 const harness = join(root, 'harness'), folder = join(root, 'company');
 await cp(source, harness, { recursive: true, filter: path => !/(^|\/)(\.git|node_modules)(\/|$)/.test(relative(source, path)) });
 // A pack change (the skill's page).
 const page = join(harness, 'skills', 'manage-on-schedule', 'SKILL.md'), original = await readFile(page);
 const install = text => writeFile(page, Buffer.concat([original, Buffer.from(text)]));
 const pkg = join(folder, 'sandbox/rer/node_modules/@runeditrun/rer'), rer = join(pkg, 'global/rer.mjs');
 const launcher = async version => {
  await writeFile(join(pkg, 'package.json'), JSON.stringify({ version }));
  await writeFile(join(pkg, 'global/update/latest.mjs'), `console.log(${JSON.stringify(version)})`);
 };
 await mkdir(join(pkg, 'global/update'), { recursive: true, mode: 0o700 });
 await launcher('1.0.0');
 // The Business edge: an existing, set-up company with nothing new, Stop when the stopped file exists.
 await writeFile(rer, `import { appendFileSync, existsSync, readFileSync } from 'node:fs';
if (process.argv[2] === '--version') { console.log(JSON.parse(readFileSync(new URL('../package.json', import.meta.url))).version); process.exit(0); }
const tool = process.argv[4];
let body = { apps: [] };
if (tool === 'read_handover') {
 appendFileSync('polls', '.');
 body = { stopped: existsSync('stopped'), sessions: [{ session: 'setup-before', state: 'finished' }], wake: [], hand_off: [], wanted: [] };
}
if (tool === 'session.report') appendFileSync('reports', process.argv.slice(5).join(' ') + '\\n');
console.log(JSON.stringify(body));
`);
 // The pass workload's edge: run-pass.sh, its lock and its stdin are real; the model is not.
 await writeFile(join(folder, 'pass.env'), `printf '%s\\t%s\\n' "$4" "$starter_wake" >> runs
[ ! -f fail-pass ] || exit 1
exit 0
`, { mode: 0o600 });
 const handover = { wake: [], hand_off: [], wanted: [] };
 const snapshot = join(folder, 'starter-wakes.json'), record = join(folder, 'starter-install.json');
 const seed = snap ?? (at => running(nextWork(handover, {}, null, at).next, at));
 await writeFile(snapshot, JSON.stringify(seed(Date.now() - 3_600_000)), { mode: 0o600 });
 const settings = join(folder, 'starter.json');
 await writeFile(settings, JSON.stringify({ folder, harness, node: process.execPath, rer, origin: 'https://business.example',
  agent: { kind: 'claude', bin: join(folder, 'claude') }, env: { HOME: folder, PATH: `${dirname(process.execPath)}:/usr/bin:/bin` } }), { mode: 0o600 });

 let service, exited, output = '';
 const start = () => {
  service = spawn(process.execPath, ['--import', new URL('./fixtures/short-poll.mjs', import.meta.url).href,
   join(harness, 'starter', 'main.mjs'), settings], { env: { HOME: folder, PATH: '/usr/bin:/bin' }, stdio: ['ignore', 'pipe', 'pipe'] });
  service.stdout.on('data', chunk => { output += chunk; });
  service.stderr.on('data', chunk => { output += chunk; });
  exited = once(service, 'close');
 };
 const stop = async () => {
  if (!service) return;
  service.kill('SIGTERM');
  assert.deepEqual(await exited, [0, null]);
  service = undefined;
 };
 t.after(async () => {
  try { await stop(); } finally {
   await chmod(join(harness, 'closed'), 0o700).catch(() => {});
   await rm(root, { recursive: true, force: true });
  }
 });
 const read = name => readFile(join(folder, name), 'utf8').catch(error => { if (error.code === 'ENOENT') return ''; throw error; });
 const runs = async () => (await read('runs')).split('\n').filter(Boolean);
 const known = async () => JSON.parse(await read('starter-install.json') || '{"acknowledged":[]}').acknowledged;
 const until = async (what, check) => {
  for (const deadline = Date.now() + 20_000; !await check();) {
   if (service?.exitCode !== null || Date.now() >= deadline) assert.fail(`${what}: ${(await runs()).join(' | ')} ${output}`);
   await delay(25, undefined, { signal: t.signal });
  }
 };
 const unlocked = async () => !(await readdir(join(folder, 'passes')).catch(() => [])).includes('.lock');
 const settled = async count => until(`${count} passes ended`, async () => (await runs()).length === count && await unlocked());
 // A quiet stretch: several further handover reads with no new pass.
 const quiet = async (what, polls = 6) => {
  const count = (await runs()).length, from = (await read('polls')).length;
  await until(what, async () => (await read('polls')).length >= from + polls);
  assert.equal((await runs()).length, count, what);
 };
 const restart = async () => { await stop(); start(); };

 // Stop, then resume: the change a watch session wakes for.
 const resume = async () => {
  await stop();
  await writeFile(join(folder, 'stopped'), '');
  start();
  await quiet('Stop holds every session');
  await rm(join(folder, 'stopped'));
 };


 return { log: () => output, harness, folder, snapshot, record, rer, launcher, page, original, install, start, stop, restart, read, runs, known, until, settled, quiet, resume };
}

test('an installed harness starts no session by itself, rides once on the next one, replays after a failure, and a restart, launcher upgrade, rollback or unreliable identity is no installation', { timeout: 120_000 }, async t => {
 const { log, harness, folder, snapshot, record, rer, launcher, page, original, install, start, stop, restart, read, runs, known, until, settled, quiet, resume } = await company(t);
 // Upgrade from a current snapshot: a starter that kept no record of installations is itself a new one, but a quiet
 // turnover starts nothing by itself. It rides on the next session, once.
 start();
 await quiet('a new installation starts nothing by itself');
 assert.deepEqual(await known(), []);
 await resume();
 await settled(1);
 await until('first installation acknowledged', async () => (await known()).length === 1);
 const [upgrade] = await runs();
 assert.equal(upgrade, `--wake\tBusiness resumed; ${installReason}`);
 const first = await known(), chosen = JSON.parse(await read('starter-wakes.json')).nextWakeAt;
 await quiet('one session for the upgrade');

 // A normal restart and a launcher upgrade are not installations.
 await restart();
 await quiet('a restart is not an installation');
 await launcher('1.1.0');
 await appendFile(rer, '// upgraded\n');
 await restart();
 await quiet('a launcher upgrade is not an installation');
 assert.equal(JSON.parse(await read('starter-wakes.json')).nextWakeAt, chosen);

 // A new pack installed while the starter runs waits for the next session: one session for both.
 await install('\nSecond revision.\n');
 await quiet('an installation waits for a session');
 await resume();
 await settled(2);
 await until('second installation acknowledged', async () => (await known()).length === 2);
 assert.equal((await runs())[1], `--wake\tBusiness resumed; ${installReason}`);
 const second = await known();
 await quiet('one session for the resumed installation');

 // A failed session acknowledges nothing and does not spin; its wake and the installation replay after restart.
 await writeFile(join(folder, 'fail-pass'), '');
 await install('\nThird revision.\n');
 await resume();
 await settled(3);
 await quiet('a failed session waits for its retry');
 assert.deepEqual(await known(), second);
 await rm(join(folder, 'fail-pass'));
 await restart();
 await settled(4);
 await until('third installation acknowledged', async () => (await known()).length === 3);
 assert.deepEqual((await runs()).slice(2), [`--wake\tBusiness resumed; ${installReason}`, `--wake\tBusiness resumed; ${installReason}`]);
 await restart();
 await quiet('the replayed installation is acknowledged');

 // An installation with the chosen time come: one session carries both, and the next is a day after it started.
 await stop();
 await install('\nFourth revision.\n');
 await writeFile(snapshot, JSON.stringify({ ...JSON.parse(await read('starter-wakes.json')), nextWakeAt: new Date(Date.now() - 60_000).toISOString() }));
 start();
 await settled(5);
 await until('fourth installation acknowledged', async () => (await known()).length === 4);
 assert.equal((await runs())[4], `--wake\t${chosenReason}; ${installReason}`);
 assert.ok(Date.parse(JSON.parse(await read('starter-wakes.json')).nextWakeAt) > Date.now() + 23 * 3_600_000);
 const fourth = await known();
 await quiet('one session for the daily installation');

 // A rollback to a pack this company already ran on, and the return, are not new.
 await stop();
 await writeFile(page, original);
 start();
 await quiet('a rollback is not an installation');
 await install('\nFourth revision.\n');
 await restart();
 await quiet('returning to a known pack is not an installation');
 assert.deepEqual(await known(), fourth);

 // An identity the starter cannot read, or a record it cannot trust, wakes nothing.
 await stop();
 await install('\nFifth revision.\n');
 await mkdir(join(harness, 'closed'));
 await writeFile(join(harness, 'closed', 'part'), 'unreadable');
 await chmod(join(harness, 'closed'), 0o000);
 start();
 await quiet('an unreadable pack wakes nothing');
 await stop();
 await chmod(join(harness, 'closed'), 0o700);
 await rm(join(harness, 'closed'), { recursive: true });
 // Torn, or holding something that is no identity.
 for (const unreliable of ['{"acknowledged":', '{"acknowledged":["invalid"]}', '{"acknowledged":[""]}']) {
  await writeFile(record, unreliable);
  start();
  await quiet(`an unreliable record wakes nothing: ${unreliable}`);
  await stop();
 }

 assert.deepEqual([first.length, second.length, fourth.length], [1, 2, 4]);
 assert.equal((await runs()).length, 5);
 assert.doesNotMatch(await read('reports'), /finished|stopped/);
 assert.doesNotMatch(log(), /could not complete a check/);
});
