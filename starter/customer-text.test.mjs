import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { lutimes, mkdir, mkdtemp, readFile, rm, symlink, utimes, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { businessFixture, rer } from './fixtures/business.mjs';
import { runPass } from './processes.mjs';

test('customers\' words go only on the word to clear, in this company only, and unfinished work keeps its own', async t => {
 const root = await mkdtemp(join(tmpdir(), 'customer-text-')), folder = join(root, 'company');
 t.after(() => rm(root, { recursive: true, force: true }));
 const harness = fileURLToPath(new URL('..', import.meta.url)), old = new Date(Date.now() - 86_400_000);
 const put = async name => {
  await mkdir(dirname(join(root, name)), { recursive: true });
  await writeFile(join(root, name), 'Hi, this is Wren Example.');
  await utimes(join(root, name), old, old);
  await utimes(dirname(join(root, name)), old, old);
 };
 const goes = ['company/passes/20261101T100000Z-claude.log', 'company/work/manager-20261101T100000Z/read.json', 'company/work/export.json'];
 const stays = ['company/passes/20261102T100000Z-claude.log', 'company/work/manager-20261102T100000Z/read.json',
  'company/work/comparisons/evidence.json', 'company/work/clone/.git/HEAD', 'company/work/move-in/tickets.json',
  'company/record/company.md', 'other/work/a.json', 'other/passes/20261101T100000Z-claude.log'];
 for (const name of [...goes, ...stays]) await put(name);
 await writeFile(join(folder, 'record/week.md'), 'Half done: work/move-in.');
 await writeFile(join(folder, 'passes/.cut-specialist.json'), JSON.stringify({ at: 'then', logs: ['20261102T100000Z-claude.log'] }));
 await symlink(join(root, 'other/work'), join(folder, 'work/elsewhere'));
 await lutimes(join(folder, 'work/elsewhere'), old, old);
 await symlink(harness, join(folder, 'pack'));

 // The scripted agent of a session at work keeps a file of its own and runs the command.
 const business = await businessFixture(t, folder, { sessions: [] }), bin = join(folder, 'claude');
 business.report = args => ({ structuredContent: args });
 const settingsFile = join(folder, 'starter.json');
 const config = { folder, harness, settingsFile, node: process.execPath, agent: { kind: 'claude', bin }, rer, env: { HOME: folder,
  PATH: `${dirname(process.execPath)}:/usr/bin:/bin`, RER_BUSINESS_STATE_DIR: business.directory,
  RER_BUSINESS_CREDENTIAL_DIR: join(business.directory, 'credentials') } };
 await writeFile(settingsFile, JSON.stringify(config));
 const session = async words => {
  await writeFile(bin, `#!/bin/bash
cat > /dev/null; mkdir -p work/now; echo mine > work/now/mine
python3 -I pack/skills/clear-customer-text/clear.py ${words} > said 2>&1
`, { mode: 0o700 });
  assert.equal(await runPass(config, ['Owner request']).completed, 0);
  return readFile(join(folder, 'said'), 'utf8');
 };
 const left = names => names.filter(name => existsSync(join(root, name)));

 const listed = await session('');
 assert.match(listed, /Would go: 1 transcript\(s\) .* 3 entries .*elsewhere, export\.json, manager-20261101T100000Z/);
 assert.match(listed, /Stays: work\/move-in: the record names it/);
 assert.deepEqual(left([...goes, ...stays]), [...goes, ...stays]);
 await session('--clear');
 assert.deepEqual(left([...goes, 'company/work/elsewhere']), []);
 assert.deepEqual(left(stays), stays);
 assert.ok(existsSync(join(folder, 'work/now/mine')));
 await session('--clear --also work/move-in');
 assert.deepEqual(left(stays), stays.filter(name => !name.includes('move-in')));
});
