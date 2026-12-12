import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { chmod, mkdir, mkdtemp, readFile, readlink, realpath, rm, symlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';

const update = fileURLToPath(new URL('./rer_update.py', import.meta.url));

// The network fixture supplies a signed installable release, with a version that can fail after selection.
const desktopCli = String.raw`
import { cpSync, mkdirSync, readFileSync, symlinkSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
const packageDir = fileURLToPath(new URL('..', import.meta.url));
const { version } = JSON.parse(readFileSync(join(packageDir, 'package.json'), 'utf8'));
if (process.argv[2] === '--version') {
 console.log(process.env.BAD_ACTIVATION === version ? 'refused' : version);
} else {
 const root = join(process.env.XDG_DATA_HOME, 'rer'), target = 'versions/' + version + '-12345678';
 mkdirSync(join(root, 'versions'), { recursive: true });
 cpSync(packageDir, join(root, target), { recursive: true });
 symlinkSync(target, join(root, 'current'));
}
`;

// npm is the network edge: this one installs the asked release's files and passes the signature check.
const npm = `#!${process.execPath}
const { mkdirSync, writeFileSync } = require('node:fs');
const args = process.argv.slice(2);
if (args[0] === 'install') {
 const version = args[1].split('@').pop(), root = args[args.indexOf('--prefix') + 1] + '/node_modules/@runeditrun/rer';
 mkdirSync(root + '/global/update', { recursive: true });
 writeFileSync(root + '/package.json', JSON.stringify({ name: '@runeditrun/rer', version }));
 writeFileSync(root + '/global/rer.mjs', ${JSON.stringify(desktopCli)});
 writeFileSync(root + '/global/update/latest.mjs', 'console.log("1.5.0")');
}
`;

test('a manager moves the company rer by asking for a newer version, and nothing else moves it', async t => {
 const folder = await realpath(await mkdtemp(join(tmpdir(), 'rer-update-')));
 t.after(() => rm(folder, { recursive: true, force: true }));
 const root = join(folder, 'sandbox/rer/node_modules/@runeditrun/rer'), tools = join(folder, 'tools'), work = join(folder, 'work');
 for (const path of [join(root, 'global/update'), tools, work]) await mkdir(path, { recursive: true });
 await writeFile(join(root, 'package.json'), '{"version": "1.4.0"}');
 await writeFile(join(root, 'global/rer.mjs'), 'console.log("1.4.0")');
 await writeFile(join(root, 'global/update/latest.mjs'), 'console.log("1.5.0")');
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
 const check = () => promisify(execFile)('python3', ['-I', '-B', update, settings, '--request-latest']);
 const request = join(work, 'rer-update');
 await writeFile(request, '1.4.9\n');
 await assert.rejects(check(), { code: 78 });
 assert.equal(await readFile(request, 'utf8'), '1.4.9\n', 'a pending request is preserved');
 await rm(request);
 await assert.rejects(check(), { code: 78 });
 await assert.rejects(readFile(request), 'an automatic retry waits after a refusal');
 await rm(join(work, 'rer-update.result'));
 await assert.rejects(check(), { code: 78 });
 assert.equal(await readFile(request, 'utf8'), '1.5.0\n');
 await mkdir(join(folder, 'passes/.lock'), { recursive: true });
 await promisify(execFile)('python3', ['-I', '-B', update, settings]);
 assert.equal(await installed(), '1.4.0', 'a running pass keeps its rer');
 await rm(join(folder, 'passes/.lock'), { recursive: true });
 assert.match(await ask('1.5.0\n'), /installed rer 1\.5\.0 \(was 1\.4\.0\)/);
 assert.equal(await installed(), '1.5.0');
 await check();
 await assert.rejects(readFile(request), 'the request is answered once');
});

test('desktop updates select and restore the company launcher while retaining the service pin', async t => {
 const folder = await realpath(await mkdtemp(join(tmpdir(), 'rer-desktop-update-')));
 t.after(() => rm(folder, { recursive: true, force: true }));
 const root = join(folder, '.rer-home/data/rer'), tools = join(folder, 'tools'), work = join(folder, 'work');
 const settings = join(folder, 'starter.json'), current = join(root, 'current'), pin = 'versions/1.4.0-abcdef01';
 const pinnedPackage = join(root, pin);
 await mkdir(join(pinnedPackage, 'global/update'), { recursive: true });
 await mkdir(tools);
 await mkdir(work);
 await writeFile(join(pinnedPackage, 'package.json'), '{"name":"@runeditrun/rer","version":"1.4.0"}');
 await writeFile(join(pinnedPackage, 'global/rer.mjs'), desktopCli);
 await writeFile(join(pinnedPackage, 'global/update/latest.mjs'), 'console.log("1.5.0")');
 await symlink(pin, current);
 await writeFile(join(root, 'install.json'), '{"channel":"npx","links":[],"previous":null}');
 await symlink(process.execPath, join(tools, 'node'));
 await writeFile(join(tools, 'npm'), npm, { mode: 0o755 });
 const config = JSON.stringify({ desktop: true, folder, node: join(tools, 'node'), rer: join(pinnedPackage, 'global/rer.mjs') });
 await writeFile(settings, config);
 const launcher = (...args) => promisify(execFile)('python3', ['-I', '-B', update, settings, ...args]);
 assert.equal((await launcher('--desktop-launcher')).stdout.trim(), join(current, 'global/rer.mjs'));
 await assert.rejects(launcher('--request-latest'), { code: 78 });
 assert.equal((await readFile(join(work, 'rer-update'), 'utf8')).trim(), '1.5.0');
 assert.match((await launcher()).stdout, /installed rer 1.5.0/);
 await launcher('--request-latest');

 const ask = async (version, opts = {}) => {
  await writeFile(join(work, 'rer-update'), version);
  return (await promisify(execFile)('python3', ['-I', '-B', update, settings], opts)).stdout;
 };
 const earlier = await readlink(current);
 assert.match(await ask('1.6.0'), /installed rer 1.6.0/);
 const selected = await readlink(current);
 assert.notEqual(selected, earlier);
 const metadata = await readFile(join(root, 'install.json'), 'utf8');
 assert.equal(JSON.parse(metadata).previous, earlier.split('/').at(-1));
 assert.match(await ask('1.7.0', { env: { ...process.env, BAD_ACTIVATION: '1.7.0' } }), /refused/);
 assert.equal(await readlink(current), selected);
 assert.equal(await readFile(join(root, 'install.json'), 'utf8'), metadata);
 assert.equal(await readFile(settings, 'utf8'), config);
 assert.ok((await readFile(join(pinnedPackage, 'package.json'), 'utf8')).includes('1.4.0'));
 await launcher('--request-latest');
});
