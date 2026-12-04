import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { mkdir, mkdtemp, realpath, rm, writeFile } from 'node:fs/promises';
import { createServer } from 'node:net';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';

const exec = promisify(execFile);
const helper = fileURLToPath(new URL('./tool-start.py', import.meta.url));

test('sealed local launches share reservations and reopen each checkout with its own runtime paths', async t => {
 const root = await realpath(await mkdtemp(join(tmpdir(), 'managed-tools-')));
 t.after(() => rm(root, { recursive: true, force: true }));
 // The company range stays below every ephemeral range (Linux 32768+, macOS 49152+), where other programs' outgoing
 // connections would take ports in it between checks; only listeners can hold it, and the helper's probe sees those.
 const opens = (port, host) => new Promise(resolve => {
  const probe = createServer().once('error', error =>
   resolve(host === '::1' && ['EAFNOSUPPORT', 'EADDRNOTAVAIL'].includes(error.code)));
  probe.listen(port, host, () => probe.close(() => resolve(true)));
 });
 let listener, busy;
 for (let tries = 0; tries < 50 && busy === undefined; tries++) {
  const base = 20000 + 20 * Math.floor(Math.random() * 600), range = Array.from({ length: 19 }, (_, i) => base + i);
  const free = await Promise.all(range.map(async port => await opens(port, '127.0.0.1') && await opens(port, '::1')));
  if (!free.every(Boolean)) continue;
  listener = createServer();
  const listening = await new Promise(resolve => listener.once('error', () => resolve(false)).listen(base + 2, '127.0.0.1', () => resolve(true)));
  if (listening) busy = base + 2;
 }
 assert.ok(busy, 'no free 19-port range below the ephemeral ports');
 t.after(() => listener.close());
 const settings = join(root, 'starter.json'), rer = join(root, 'rer.mjs'), temp = join(root, 'short-tmp');
 const keys = ['RER_LOCAL_PORTS', 'TMPDIR', 'RER_HOME', 'RER_SERVERS_DIR', 'RER_JOBS_DIR', 'RER_DOOR_DIR',
  'RER_OWNER_BROWSER_HOME', 'PLAYWRIGHT_BROWSERS_PATH'];
 await Promise.all(['inkwell', 'second', 'full', 'short-tmp'].map(name => mkdir(join(root, name))));
 await writeFile(rer, `process.stdout.write(JSON.stringify({cwd: process.cwd(), args: process.argv.slice(2),
  env: Object.fromEntries(${JSON.stringify(keys)}.map(key => [key, process.env[key]]))}));`);
 await writeFile(settings, JSON.stringify({ folder: root, node: process.execPath, rer,
  seal: { ports: `${busy - 2}-${busy + 16}`, reservedPorts: [String(busy - 2)] },
  env: { RER_HOME: join(root, 'company-home'), PLAYWRIGHT_BROWSERS_PATH: join(root, 'company-browsers') } }), { mode: 0o600 });
 const run = (...args) => exec('python3', ['-I', helper, ...args], { cwd: root,
  env: { ...process.env, STARTER_SEALED: '1', RER_HARNESS_SETTINGS: settings, CLAUDE_CODE_TMPDIR: temp,
   TMPDIR: root, RER_SERVERS_DIR: '/shared/servers', RER_JOBS_DIR: '/shared/jobs', RER_DOOR_DIR: '/shared/door',
   PLAYWRIGHT_BROWSERS_PATH: '/shared/browsers' } });
 const call = async (...args) => JSON.parse((await run(...args)).stdout);
 await run('reserve', String(busy - 1));
 const [first, second, repeated] = await Promise.all([call('inkwell', 'setup', '--answers', 'answers.json'),
  call('--helpers', '2', 'second', 'dev'), call('inkwell', 'dev')]);
 const block = row => row.env.RER_LOCAL_PORTS.split('-').map(Number);
 const low = row => block(row)[0];
 const [left, right] = [block(first), block(second)].sort((a, b) => a[0] - b[0]);
 assert.deepEqual([left[0], left[1] + 1, right[1]], [busy + 1, right[0], busy + 16]);
 assert.equal(block(first)[1] - low(first), 6);
 assert.equal(block(second)[1] - low(second), 8);
 assert.equal(first.cwd, join(root, 'inkwell'));
 assert.equal(second.cwd, join(root, 'second'));
 assert.deepEqual(first.args, ['setup', '--port', String(low(first)), '--answers', 'answers.json']);
 assert.deepEqual(second.args, ['dev', '--port', String(low(second))]);
 assert.deepEqual(repeated.env, first.env);
 for (const row of [first, second]) {
  const home = row.env.RER_HOME;
  assert.ok(home.startsWith(root + '/'));
  assert.equal(row.env.TMPDIR, temp);
  assert.ok(row.env.RER_OWNER_BROWSER_HOME.startsWith(root + '/'));
  assert.equal(await realpath(row.env.RER_OWNER_BROWSER_HOME), row.env.RER_OWNER_BROWSER_HOME);
  assert.equal(row.env.PLAYWRIGHT_BROWSERS_PATH, join(root, 'company-browsers'));
  for (const name of ['SERVERS', 'JOBS', 'DOOR']) assert.equal(row.env[`RER_${name}_DIR`], join(home, name.toLowerCase()));
 }
 assert.notEqual(first.env.RER_HOME, second.env.RER_HOME);
 assert.notEqual(first.env.RER_OWNER_BROWSER_HOME, second.env.RER_OWNER_BROWSER_HOME);
 assert.deepEqual((await call('./inkwell', 'preview')).env, first.env);
 assert.deepEqual(await call('inkwell', 'preview', '--stop'), { ...first, args: ['preview', '--stop'] });
 assert.deepEqual(await call('second', 'dev', '--stop'), { ...second, args: ['dev', '--stop'] });
 assert.deepEqual(await call('second', 'dev'), second);
 await assert.rejects(run('--helpers', '3', 'second', 'dev'), /already holds/);
 await assert.rejects(run('reserve', String(low(first))), /overlaps a managed tool/);
 await assert.rejects(run('full', 'dev'), /No free contiguous block/);
});
