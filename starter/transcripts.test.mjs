import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdir, mkdtemp, readdir, readFile, rm, utimes, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

test('a company’s first session deletes no old transcript, a later one only those written since and past the owner’s number of days', async t => {
 const folder = await mkdtemp(join(tmpdir(), 'transcripts-')), passes = join(folder, 'passes'), rule = join(passes, 'transcripts.json');
 t.after(() => rm(folder, { recursive: true, force: true }));
 await mkdir(passes);
 await writeFile(join(folder, 'claude'), '#!/bin/bash\ncat > /dev/null\n', { mode: 0o700 });
 await writeFile(join(folder, 'starter.json'), JSON.stringify({ folder, agent: { kind: 'claude', bin: join(folder, 'claude') }, env: {} }));
 const ago = days => new Date(Date.now() - days * 86_400_000), at = days => ago(days).toISOString().slice(0, 19) + 'Z';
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
});
