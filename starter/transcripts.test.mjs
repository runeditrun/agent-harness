import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { lutimes, mkdir, mkdtemp, readdir, readFile, rename, rm, symlink, utimes, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const ago = days => new Date(Date.now() - days * 86_400_000), at = days => ago(days).toISOString().slice(0, 19) + 'Z';
const agent = fileURLToPath(new URL('agent_pool.py', import.meta.url));
const clear = fileURLToPath(new URL('../skills/clear-customer-text/clear.py', import.meta.url));

test('a company’s first session deletes nothing old, a later one only transcripts and their sessions’ own folders from since then and past the owner’s number of days', async t => {
 const folder = await mkdtemp(join(tmpdir(), 'transcripts-')), passes = join(folder, 'passes'), rule = join(passes, 'transcripts.json');
 t.after(() => rm(folder, { recursive: true, force: true }));
 await mkdir(passes);
 await writeFile(join(folder, 'claude'), '#!/bin/bash\ncat > /dev/null\n', { mode: 0o700 });
 await writeFile(join(folder, 'starter.json'), JSON.stringify({ folder, agent: { kind: 'claude', bin: join(folder, 'claude') }, env: {} }));
 const old = async (name, days) => { await writeFile(join(passes, name), 'x'); await utimes(join(passes, name), ago(days), ago(days)); };
 let count = 0;
 const session = () => execFileSync('python3', ['-I', agent, join(folder, 'starter.json'), join(passes, `new-${count++}`), '--setup'], { input: '' });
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

async function company(t) {
 const root = await mkdtemp(join(tmpdir(), 'record-links-')), folder = join(root, 'company');
 t.after(() => rm(root, { recursive: true, force: true }));
 const passes = join(folder, 'passes'), work = join(folder, 'work'), settings = join(folder, 'starter.json');
 for (const name of ['passes', 'work', 'pack', 'record', 'operations']) await mkdir(join(folder, name), { recursive: true });
 await writeFile(join(passes, 'transcripts.json'), JSON.stringify({ keep_days: 30, since: at(60), work_since: at(60) }));
 await writeFile(settings, JSON.stringify({ folder, agent: { kind: 'claude', bin: '/bin/cat' }, env: {} }));
 const own = async (seat, days, text) => {
  const name = seat + '-' + at(days).replace(/[-:]/g, ''), path = join(work, name);
  await mkdir(path);
  await writeFile(join(path, 'note'), text ?? name + '\n');
  for (const part of [join(path, 'note'), path]) await utimes(part, ago(days), ago(days));
  return name;
 };
 let count = 0;
 const session = async (...paths) => {
  const prefix = join(passes, `return-${count++}`);
  const run = spawnSync('python3', ['-I', agent, settings, prefix, '--', '/bin/cat', ...paths],
   { cwd: folder, env: { HOME: folder, PATH: process.env.PATH, RER_SESSION_MODE: 'manager' }, input: '', timeout: 10_000 });
  const log = await readFile(prefix + '-claude.log', 'utf8');
  assert.equal(run.status, 0, log + 'Left in work: ' + (await readdir(work)).join(', '));
  return log;
 };
 return { root, folder, work, own, session };
}

test('a returning manager can still open files the record names through local work links', async t => {
 const { root, folder, work, own, session } = await company(t);
 const record = join(folder, 'record'), operations = join(folder, 'operations');
 await mkdir(join(work, 'evidence'));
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

 assert.equal(await session(...paths), expected);
 assert.deepEqual((await readdir(work)).sort(), ['current', 'evidence', summary, detail, receipt, plan, invoice, draft, index].sort());
});

function checkDryRun(folder, stays, goes) {
 const listed = execFileSync('python3', ['-I', clear, folder], { encoding: 'utf8', timeout: 10000 });
 for (const name of stays) assert.ok(listed.includes(`Stays: work/${name}: the record names it`), listed);
 assert.ok(listed.split('\n')[0].endsWith(`: ${goes.join(', ')}.`), listed);
}

function cannotScan(folder, page) {
 const dry = spawnSync('python3', ['-I', clear, folder], { encoding: 'utf8' });
 assert.equal(dry.status, 2, dry.stdout + dry.stderr);
 assert.ok(dry.stderr.includes(`nothing is deleted: ${page} cannot be read`), dry.stderr);
}

test('a page reached by coming back into the company names work through every local link', async t => {
 const { root, folder, work, own } = await company(t);
 const first = await own('manager', 40), middle = await own('manager', 41), last = await own('specialist', 42);
 const done = await own('manager', 43), outside = await own('specialist', 44);
 const alias = join(root, 'company alias'), orders = join(folder, 'record/orders.md');
 await symlink(folder, alias);
 await writeFile(join(folder, 'record/week.md'), `Finished: ${done}.`);
 await writeFile(join(folder, 'orders'), `See work/${first}/receipt.`);
 await symlink(join(alias, 'work', middle, 'order'), join(work, first, 'receipt'));
 await symlink(`../../../company/work/${last}/note`, join(work, middle, 'order'));
 await writeFile(join(root, 'other'), `work/${outside}/note`);
 const other = join(folder, 'operations/other.md');
 await symlink(`${alias}/../other`, other);
 cannotScan(folder, other);
 await rename(other, join(folder, 'operations/other')); // An outside attachment is never read as a page.

 for (const target of ['../../company/orders', join(alias, 'orders')]) {
  await symlink(target, orders);
  assert.equal(await readFile(orders, 'utf8'), `See work/${first}/receipt.`);
  assert.equal(await readFile(join(work, first, 'receipt'), 'utf8'), last + '\n');
  checkDryRun(folder, [first, middle, last], [done, outside]);
  await rm(orders);
 }
 await symlink(join(work, middle, 'note'), join(root, 'receipt'));
 await symlink(join(work, last, 'note'), join(root, 'receipt copy'));
 await writeFile(join(folder, 'record/week.md'), `Open work/${first}/../../../receipt copy. More to do.`);
 checkDryRun(folder, [first, last], [done, middle, outside].sort());
});

test('short paths and names with spaces keep the linked work without keeping a shorter alias', async t => {
 const { folder, work, own } = await company(t);
 const pass = await own('manager', 40), short = await own('specialist', 41), full = await own('specialist', 42);
 const quoted = await own('manager', 43), unused = await own('manager', 44);
 await symlink(`../${short}/note`, join(work, pass, 'invoice'));
 await symlink(`../${full}/note`, join(work, pass, 'signed receipt'));
 await symlink(`../${quoted}/note`, join(work, pass, 'order copy'));
 await symlink(`../${unused}/note`, join(work, pass, 'order'));
 await writeFile(join(folder, 'record/week.md'), `Read \`work/${pass}/order `.padStart(65536) +
  `copy\`. Check ${pass}/invoice and work/${pass}/signed receipt today.`);
 checkDryRun(folder, [pass, short, full, quoted], [unused]);
});

for (const [stored, written] of [['order (final).pdf', 'Order (final).pdf'], ['café (final).pdf', 'cafe\u0301 (final).pdf']]) {
 test(`a record spelling ${written} keeps only the evidence that spelling opens`, async t => {
  const { folder, work, own, session } = await company(t);
  const pass = await own('manager', 40), original = await own('specialist', 41), other = await own('specialist', 42);
  const short = await own('manager', 43), path = `work/${pass}/${written}`;
  await symlink(`../${original}/note`, join(work, pass, stored));
  await symlink(`../${short}/note`, join(work, pass, stored.split(' ')[0]));
  await writeFile(join(folder, 'record/week.md'), `Read \`${path}\` today.\n`.repeat(10000));

  // On a volume that distinguishes the spellings, first try a missing name, then a separate link.
  const same = existsSync(join(folder, path));
  if (!same) {
   checkDryRun(folder, [pass], [original, other, short].sort());
   await symlink(`../${other}/note`, join(folder, path));
  }
  const [target, unused] = same ? [original, other] : [other, original];
  assert.equal(await readFile(join(folder, path), 'utf8'), target + '\n');
  checkDryRun(folder, [pass, target], [short, unused].sort());
  assert.equal(await session(path), target + '\n');
  assert.deepEqual((await readdir(work)).sort(), [pass, target].sort());
 });
}

test('the first work entry and every pass reached on reentry keep their directory spellings', async t => {
 const { root, folder, work, own } = await company(t);
 const first = await own('manager', 40), middle = await own('manager', 41), last = await own('specialist', 42);
 const done = await own('specialist', 43);
 const insensitive = existsSync(join(folder, 'WORK', first.toUpperCase(), 'note'));
 // Exercise the same path through an explicit alias on a case-sensitive volume.
 if (!insensitive) await symlink('work', join(folder, 'WORK'));
 const spelling = name => insensitive ? name.toUpperCase() : name;
 const orders = 'orders', path = `WORK/${spelling(orders)}/receipt`;
 await symlink(spelling(first), join(work, orders));
 await symlink(join(root, spelling('company'), 'WORK', spelling(middle), 'order'), join(work, first, 'receipt'));
 await symlink(`../${spelling(last)}/note`, join(work, middle, 'order'));
 await writeFile(join(folder, 'operations/week.md'), `See ${path}.`);
 assert.equal(await readFile(join(folder, path), 'utf8'), last + '\n');
 checkDryRun(folder, [orders, first, middle, last], [done]);
});

for (const [linked, plain] of [['record', 'operations'], ['operations', 'record']]) {
 test(`work stays while ${linked} is a directory link, even with a page in ${plain}`, async t => {
  const { folder, work, own, session } = await company(t);
  const evidence = await own('manager', 40), done = await own('specialist', 41);
  const log = join(folder, 'passes/setup-old-claude.log');
  await writeFile(log, 'Old transcript');
  await utimes(log, ago(40), ago(40));
  await writeFile(join(folder, plain, 'week.md'), 'This week');
  await writeFile(join(folder, linked, 'orders.md'), `See work/${evidence}/note.`);
  await rename(join(folder, linked), join(folder, 'notes'));
  await symlink('notes', join(folder, linked));

  cannotScan(folder, join(folder, linked));
  await session();
  assert.deepEqual((await readdir(work)).sort(), [evidence, done]);
  await assert.rejects(readFile(log), { code: 'ENOENT' });

  await rm(join(folder, linked));
  await rename(join(folder, 'notes'), join(folder, linked));
  const listed = execFileSync('python3', ['-I', clear, folder], { encoding: 'utf8' });
  assert.ok(listed.includes(`Stays: work/${evidence}: the record names it`), listed);
  assert.ok(listed.split('\n')[0].endsWith(`: ${done}.`), listed);
  assert.equal(await session(`work/${evidence}/note`), evidence + '\n');
  assert.deepEqual(await readdir(work), [evidence]);
 });
}

test('only a local linked page can serve as the sole markdown page for expiry', async t => {
 const { root, folder, work, own, session } = await company(t);
 const evidence = await own('manager', 40), done = await own('specialist', 41);
 await writeFile(join(root, 'outside'), `work/${done}/note`);
 await symlink('../../outside', join(folder, 'record/week.md'));
 await session();
 assert.deepEqual((await readdir(work)).sort(), [evidence, done]);

 await writeFile(join(folder, 'orders'), `work/${evidence}/note`);
 await symlink('../orders', join(folder, 'operations/orders.md'));
 await session();
 assert.deepEqual((await readdir(work)).sort(), [evidence, done]);
 await rm(join(folder, 'record/week.md'));
 await session();
 assert.deepEqual(await readdir(work), [evidence]);
});

test('a linked page names the whole filename, even across reads and amid path-like prose', async t => {
 const { folder, work, own, session } = await company(t);
 const pass = await own('manager', 40), short = await own('specialist', 41), pdf = await own('manager', 42);
 const detail = await own('specialist', 43);
 const order = 'order (1).pdf', receipt = "order #5, [paid] & Jo's 50%!.txt";
 for (const [name, target] of [['order', short], [order, pdf], [receipt, detail]]) {
  await symlink(`../${target}/note`, join(work, pass, name));
  await lutimes(join(work, pass, name), ago(40), ago(40));
 }
 await utimes(join(work, pass), ago(40), ago(40));
 await writeFile(join(work, 'status'), 'unused');
 // Put the middle of network/status right at the start of the overlap.
 await writeFile(join(folder, 'record/numbers'), 'net'.padStart(65536 - 4096) + 'work/status'.padEnd(5000));
 await writeFile(join(folder, 'orders'), `Open \`work/${pass}/order (`.padStart(65536) +
  `1).pdf\`.\n` + 'network/status is up and work/missing has no receipt yet.\n'.repeat(10000) +
  `See ${pass}/${receipt} today.`);
 await symlink('../orders', join(folder, 'operations/orders.md'));
 checkDryRun(folder, [pass, pdf, detail], [short, 'status']);
 assert.equal(await session(`work/${pass}/${order}`, `work/${pass}/${receipt}`), `${pdf}\n${detail}\n`);
 assert.deepEqual((await readdir(work)).sort(), [pass, pdf, detail, 'status'].sort());
});

test('a directory linked into the record still opens the evidence linked inside it', async t => {
 const { folder, work, own, session } = await company(t);
 const pass = await own('manager', 40), evidence = await own('manager', 41), done = await own('specialist', 42);
 await writeFile(join(folder, 'record/week.md'), 'See orders/latest.');
 await symlink(`../work/${pass}`, join(folder, 'record/orders'));
 await symlink(`../${evidence}/note`, join(work, pass, 'latest'));
 for (const path of [join(work, pass, 'latest'), join(work, pass)]) await lutimes(path, ago(40), ago(40));
 checkDryRun(folder, [pass, evidence], [done]);
 assert.equal(await session('record/orders/latest'), evidence + '\n');
 assert.deepEqual((await readdir(work)).sort(), [pass, evidence].sort());
});

test('an outside operations page blocks work cleanup even with an ordinary record page', async t => {
 const { root, folder, work, own, session } = await company(t);
 const evidence = await own('manager', 40), done = await own('specialist', 41);
 const page = join(folder, 'operations/orders.md');
 await writeFile(join(folder, 'record/week.md'), 'This week.');
 await writeFile(join(root, 'orders.md'), `See work/${evidence}/note.`);
 await symlink('../../orders.md', page);
 cannotScan(folder, page);
 assert.equal(await session(`work/${evidence}/note`), evidence + '\n');
 assert.deepEqual((await readdir(work)).sort(), [evidence, done]);
 await rm(page);
 await rename(join(root, 'orders.md'), page);
 checkDryRun(folder, [evidence], [done]);
 await session();
 assert.deepEqual(await readdir(work), [evidence]);
});
