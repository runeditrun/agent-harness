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
 const listener = createServer();
 await new Promise((resolve, reject) => listener.once('error', reject).listen(0, '127.0.0.1', resolve));
 t.after(() => listener.close());
 const busy = listener.address().port;
 const settings = join(root, 'starter.json'), rer = join(root, 'rer.mjs'), temp = join(root, 'short-tmp');
 const keys = ['RER_LOCAL_PORTS', 'TMPDIR', 'RER_HOME', 'RER_SERVERS_DIR', 'RER_JOBS_DIR', 'RER_DOOR_DIR'];
 await Promise.all(['inkwell', 'second', 'full', 'short-tmp'].map(name => mkdir(join(root, name))));
 await writeFile(rer, `process.stdout.write(JSON.stringify({cwd: process.cwd(), args: process.argv.slice(2),
  env: Object.fromEntries(${JSON.stringify(keys)}.map(key => [key, process.env[key]]))}));`);
 await writeFile(settings, JSON.stringify({ folder: root, node: process.execPath, rer,
  seal: { ports: `${busy - 2}-${busy + 14}`, reservedPorts: [String(busy - 2)] },
  env: { RER_HOME: join(root, 'company-home') } }), { mode: 0o600 });
 const run = (...args) => exec('python3', ['-I', helper, ...args], { cwd: root,
  env: { ...process.env, STARTER_SEALED: '1', RER_HARNESS_SETTINGS: settings, CLAUDE_CODE_TMPDIR: temp,
   TMPDIR: root, RER_SERVERS_DIR: '/shared/servers', RER_JOBS_DIR: '/shared/jobs', RER_DOOR_DIR: '/shared/door' } });
 const call = async (...args) => JSON.parse((await run(...args)).stdout);
 await run('reserve', String(busy - 1));
 const [first, second, repeated] = await Promise.all([call('inkwell', 'setup', '--answers', 'answers.json'),
  call('second', 'dev'), call('inkwell', 'dev')]);
 const low = row => row.env.RER_LOCAL_PORTS.split('-').map(Number)[0];
 assert.deepEqual([low(first), low(second)].sort((a, b) => a - b), [busy + 1, busy + 8]);
 assert.equal(first.cwd, join(root, 'inkwell'));
 assert.equal(second.cwd, join(root, 'second'));
 assert.deepEqual(first.args, ['setup', '--port', String(low(first)), '--answers', 'answers.json']);
 assert.deepEqual(second.args, ['dev', '--port', String(low(second))]);
 assert.deepEqual(repeated.env, first.env);
 for (const row of [first, second]) {
  const home = row.env.RER_HOME;
  assert.ok(home.startsWith(root + '/'));
  assert.equal(row.env.TMPDIR, temp);
  for (const name of ['SERVERS', 'JOBS', 'DOOR']) assert.equal(row.env[`RER_${name}_DIR`], join(home, name.toLowerCase()));
 }
 assert.notEqual(first.env.RER_HOME, second.env.RER_HOME);
 assert.deepEqual((await call('./inkwell', 'preview')).env, first.env);
 assert.deepEqual(await call('inkwell', 'preview', '--stop'), { ...first, args: ['preview', '--stop'] });
 await assert.rejects(run('reserve', String(low(first))), /overlaps a managed tool/);
 await assert.rejects(run('full', 'dev'), /No free contiguous block/);
});
