import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { chmod, mkdir, mkdtemp, readFile, realpath, rm, symlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';

const update = fileURLToPath(new URL('./rer_update.py', import.meta.url));

// npm is the network edge: this one installs the asked release's files and passes the signature check.
const npm = `#!${process.execPath}
const { mkdirSync, writeFileSync } = require('node:fs');
const args = process.argv.slice(2);
if (args[0] === 'install') {
 const version = args[1].split('@').pop(), root = args[args.indexOf('--prefix') + 1] + '/node_modules/@runeditrun/rer';
 mkdirSync(root + '/global', { recursive: true });
 writeFileSync(root + '/package.json', JSON.stringify({ version }));
 writeFileSync(root + '/global/rer.mjs', 'console.log(' + JSON.stringify(version) + ')');
}
`;

test('a manager moves the company rer by asking for a newer version, and nothing else moves it', async t => {
 const folder = await realpath(await mkdtemp(join(tmpdir(), 'rer-update-')));
 t.after(() => rm(folder, { recursive: true, force: true }));
 const root = join(folder, 'sandbox/rer/node_modules/@runeditrun/rer'), tools = join(folder, 'tools'), work = join(folder, 'work');
 for (const path of [join(root, 'global'), tools, work]) await mkdir(path, { recursive: true });
 await writeFile(join(root, 'package.json'), '{"version": "1.4.0"}');
 await symlink(process.execPath, join(tools, 'node'));
 await writeFile(join(tools, 'npm'), npm);
 await chmod(join(tools, 'npm'), 0o755);
 const settings = join(folder, 'starter.json');
 await writeFile(settings, JSON.stringify({ folder, node: join(tools, 'node'), rer: join(root, 'global/rer.mjs') }));
 const installed = async () => JSON.parse(await readFile(join(root, 'package.json'), 'utf8')).version;
 const ask = async text => {
  await writeFile(join(work, 'rer-update'), text);
  await promisify(execFile)('python3', ['-I', '-B', update, settings]);
  return readFile(join(work, 'rer-update.result'), 'utf8');
 };
 for (const text of ['1.3.9\n', '1.4.0', 'latest', '1.5.0 --registry=https://other.example/', 'file:../mine']) {
  assert.match(await ask(text), /refused/, text);
  assert.equal(await installed(), '1.4.0', text);
 }
 await mkdir(join(folder, 'passes/.lock'), { recursive: true });
 await writeFile(join(work, 'rer-update'), '1.5.0');
 await promisify(execFile)('python3', ['-I', '-B', update, settings]);
 assert.equal(await installed(), '1.4.0', 'a running pass keeps its rer');
 await rm(join(folder, 'passes/.lock'), { recursive: true });
 assert.match(await ask('1.5.0\n'), /installed rer 1\.5\.0 \(was 1\.4\.0\)/);
 assert.equal(await installed(), '1.5.0');
 await assert.rejects(readFile(join(work, 'rer-update')), 'the request is answered once');
});
