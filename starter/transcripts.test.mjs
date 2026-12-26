import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { lutimes, mkdir, mkdtemp, readdir, readFile, rm, symlink, utimes, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const ago = days => new Date(Date.now() - days * 86_400_000), at = days => ago(days).toISOString().slice(0, 19) + 'Z';

test('a company’s first session deletes nothing old, a later one only transcripts and their sessions’ own folders from since then and past the owner’s number of days', async t => {
 const folder = await mkdtemp(join(tmpdir(), 'transcripts-')), passes = join(folder, 'passes'), rule = join(passes, 'transcripts.json');
 t.after(() => rm(folder, { recursive: true, force: true }));
 await mkdir(passes);
 await writeFile(join(folder, 'claude'), '#!/bin/bash\ncat > /dev/null\n', { mode: 0o700 });
 await writeFile(join(folder, 'starter.json'), JSON.stringify({ folder, agent: { kind: 'claude', bin: join(folder, 'claude') }, env: {} }));
 const old = async (name, days) => { await writeFile(join(passes, name), 'x'); await utimes(join(passes, name), ago(days), ago(days)); };
 let count = 0;
 const session = () => execFileSync('python3', ['-I', fileURLToPath(new URL('agent_pool.py', import.meta.url)), join(folder, 'starter.json'), join(passes, `new-${count++}`), '--setup'], { input: '' });
 const left = async () => (await readdir(passes)).filter(name => /^(2026|setup)/.test(name)).sort();
 const all = ['20260101T000000Z-claude.log', '20260301T000000Z-codex.log', '20260302T000000Z-claude.log', '20260401T000000Z-claude.log', 'setup-one-claude.log'];
 for (const [i, days] of [60, 40, 40, 20, 40].entries()) await old(all[i], days);
 await writeFile(join(passes, '.cut-manager.json'), JSON.stringify({ at: at(40), logs: [join(passes, all[2])] }));

 session();
 assert.deepEqual(await left(), all);
 const { keep_days, since } = JSON.parse(await readFile(rule, 'utf8'));
 assert.ok(keep_days > 0 && Math.abs(Date.parse(since) - Date.now()) < 60_000);
 for (const odd of ['', '{}', '[]', JSON.stringify({ since: at(50) }), JSON.stringify({ keep_days: 30 }), JSON.stringify({ keep_days: 30, since: 'then' }),
  ...['30', 0, -1, 1.5, true, null].map(days => JSON.stringify({ keep_days: days, since: at(50) }))]) {
  await writeFile(rule, odd);
  session();
  assert.deepEqual(await left(), all, odd);
 }
 // The count began fifty days ago: one from before it stays, and so do a recent one and the one a cut session goes on from.
 await writeFile(rule, JSON.stringify({ keep_days: 30, since: at(50) }));
 session();
 assert.deepEqual(await left(), [all[0], all[2], all[3]]);

 // A session's own folder goes with its transcript, on the same terms, counted from the first session that knew of folders.
 const work = join(folder, 'work'), stamp = days => ago(days).toISOString().replace(/[-:]|\.\d+/g, ''), kept = [];
 const own = async (days, stays, { file = 'read.json', touched = days, log = days } = {}) => {
  const name = `manager-${stamp(days)}`, path = join(work, name);
  await mkdir(join(path, file, '..'), { recursive: true });
  await writeFile(join(path, file), 'Hi, this is Wren Example.');
  for (const part of [join(path, file), join(path, file, '..'), path]) await utimes(part, ago(touched), ago(touched));
  if (log) await old(`${stamp(days)}-claude.log`, log);
  if (stays) kept.push(name);
  return name;
 };
 const folders = async () => (await readdir(work)).sort();
 await own(60, true);
 const done = await own(41, false), gone = await own(42, false, { log: 0 });
 await own(43, true, { touched: 5 });
 await own(44, true, { log: 5 });
 await own(45, true, { file: 'clone/.git/HEAD' });
 await own(46, true, { touched: 55 });
 const noted = await own(47, true), cut = await own(48, true), linked = `manager-${stamp(49)}`;
 await mkdir(join(work, 'deploy'));
 await mkdir(join(folder, 'elsewhere'));
 await writeFile(join(folder, 'elsewhere', 'kept'), '');
 await symlink(join(folder, 'elsewhere'), join(work, linked));
 await symlink(join(folder, 'elsewhere'), join(work, done, 'out'));
 for (const path of [join(work, linked), join(work, done, 'out'), join(work, done)]) await lutimes(path, ago(41), ago(41));
 kept.push(linked, 'deploy');
 await writeFile(join(passes, '.cut-manager.json'), JSON.stringify({ at: at(48), logs: [join(passes, `${cut.slice(8)}-claude.log`)] }));
 const everything = await folders();
 // A rule from before folders counted: this session only starts the count.
 await writeFile(rule, JSON.stringify({ keep_days: 30, since: at(70) }));
 session();
 assert.deepEqual(await folders(), everything);
 const counted = JSON.parse(await readFile(rule, 'utf8'));
 assert.equal(counted.keep_days, 30);
 assert.ok(Math.abs(Date.parse(counted.work_since) - Date.now()) < 60_000);
 // No record to read, then a rule that is odd: nothing goes.
 await writeFile(rule, JSON.stringify({ keep_days: 30, since: at(70), work_since: at(50) }));
 session();
 assert.deepEqual(await folders(), everything);
 await mkdir(join(folder, 'record'));
 await writeFile(join(folder, 'record', 'week.md'), `Half done: work/${noted}/read.json. Pass ${done} went well.`);
 await writeFile(rule, JSON.stringify({ keep_days: 30, since: at(70), work_since: 'then' }));
 session();
 assert.deepEqual(await folders(), everything);
 await writeFile(rule, JSON.stringify({ keep_days: 30, since: at(70), work_since: at(50) }));
 session();
 assert.deepEqual(await folders(), kept.sort(), gone);
 assert.deepEqual(await readdir(join(folder, 'elsewhere')), ['kept']);
});

test('a returning manager can still open files the record names through local work links', async t => {
 const root = await mkdtemp(join(tmpdir(), 'record-links-')), folder = join(root, 'company');
 t.after(() => rm(root, { recursive: true, force: true }));
 const passes = join(folder, 'passes'), work = join(folder, 'work'), record = join(folder, 'record'), operations = join(folder, 'operations');
 for (const path of [passes, join(work, 'evidence'), record, operations]) await mkdir(path, { recursive: true });
 await writeFile(join(passes, 'transcripts.json'), JSON.stringify({ keep_days: 30, since: at(60), work_since: at(60) }));
 const own = async (seat, days, text) => {
  const name = seat + '-' + at(days).replace(/[-:]/g, ''), path = join(work, name);
  await mkdir(path);
  await writeFile(join(path, 'note'), text ?? name + '\n');
  for (const part of [join(path, 'note'), path]) await utimes(part, ago(days), ago(days));
  return name;
 };
 const summary = await own('manager', 40), detail = await own('specialist', 41), receipt = await own('manager', 42);
 const done = await own('manager', 43), other = await own('specialist', 44);
 await symlink(`../${summary}/note`, join(work, 'evidence/summary'));
 await symlink('../work/evidence/summary', join(record, 'summary'));
 await symlink(`../${detail}`, join(work, 'evidence/latest'));
 await symlink('evidence/latest', join(work, 'current'));
 await symlink('../work/current/note', join(operations, 'detail'));
 await symlink(`../${receipt}/note`, join(work, 'evidence/receipt'));
 await writeFile(join(record, 'week.md'), `See work/evidence/receipt. Pass ${done} is finished.`);

 // A linked page can name other work, even when the page itself lives in an old session.
 const plan = await own('manager', 45), invoice = await own('specialist', 46), draft = await own('manager', 47);
 // Split a reference across reads. Its prefix is a different, unused alias.
 const index = await own('specialist', 48, 'work/evidence/in'.padStart(65536) + `voice and ${draft}/note.`);
 const unused = await own('manager', 49), unrelated = await own('specialist', 50);
 await mkdir(join(folder, 'notes'));
 await writeFile(join(folder, 'notes/plan'), `Open work/${plan}/note.`);
 await writeFile(join(folder, 'notes/unused'), `work/${unused}/note`);
 await symlink('../notes/plan', join(record, 'plan.md'));
 await symlink('../notes', join(record, 'archive')); // Do not walk the rest of the directory.
 await symlink(`../${invoice}/note`, join(work, 'evidence/invoice'));
 await symlink(`../${unrelated}/note`, join(work, 'evidence/in'));
 await symlink(join(work, index, 'note'), join(folder, 'notes/index'));
 await symlink('../notes/index', join(operations, 'orders'));

 await symlink('missing', join(record, 'broken'));
 await symlink('x'.repeat(300), join(record, 'too-long'));
 await symlink('cycle', join(operations, 'cycle'));
 await writeFile(join(root, 'outside'), `work/${other}/note`);
 await symlink('../../outside', join(record, 'outside'));

 const paths = ['record/summary', 'operations/detail', 'work/evidence/receipt',
  `work/${plan}/note`, 'work/evidence/invoice', `work/${draft}/note`];
 const expected = `${summary}\n${detail}\n${receipt}\n${plan}\n${invoice}\n${draft}\n`;
 assert.equal((await Promise.all(paths.map(path => readFile(join(folder, path), 'utf8')))).join(''), expected);

 const settings = join(folder, 'starter.json'), prefix = join(passes, 'return');
 await writeFile(settings, JSON.stringify({ folder, agent: { kind: 'claude', bin: '/bin/cat' }, env: {} }));
 const agent = fileURLToPath(new URL('agent_pool.py', import.meta.url));
 const session = spawnSync('python3', ['-I', agent, settings, prefix, '--', '/bin/cat', ...paths],
  { cwd: folder, env: { HOME: folder, PATH: process.env.PATH, RER_SESSION_MODE: 'manager' }, input: '', timeout: 10_000 });
 const log = await readFile(prefix + '-claude.log', 'utf8');
 const left = (await readdir(work)).sort();
 assert.equal(session.status, 0, log + 'Left in work: ' + left.join(', '));
 assert.equal(log, expected);
 assert.deepEqual(left, ['current', 'evidence', summary, detail, receipt, plan, invoice, draft, index].sort());
});
