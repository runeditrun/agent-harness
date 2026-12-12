import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { businessFixture, rer } from './fixtures/business.mjs';
import { runPass, runSpecialists } from './processes.mjs';

async function scheduled(t, { specialist = false, exit = 0, mode = 'running' } = {}) {
 const folder = await mkdtemp(join(tmpdir(), 'scheduled-'));
 t.after(() => rm(folder, { recursive: true, force: true }));
 const handover = { sessions: [{ session: 'setup-earlier', state: 'working' }] };
 const business = await businessFixture(t, folder, handover);
 const reports = [], lock = join(folder, 'passes', specialist ? '.specialist-lock' : '.lock');
 business.report = args => {
  reports.push({ ...args, locked: existsSync(lock) });
  const { session, state } = args;
  if (state === 'started' || state === 'working') {
   handover.sessions.push({ session, state: mode === 'closed' ? 'finished' : state });
   business.mode = mode;
  } else if (mode === 'refused') {
   return { isError: true, structuredContent: { status: 'refused', code: 'business_paused', message: 'Private refusal detail' } };
  }
  return { structuredContent: { ...args, reported_at: new Date().toISOString() } };
 };

 // Only the model CLI and Business transport are fixtures. Both reports pass through the real paired rer.
 const bin = join(folder, 'claude'), settingsFile = join(folder, 'starter.json');
 const progress = ['--state', specialist ? 'started' : 'working', '--words', 'Checking the site.'];
 if (!specialist) progress.push('--tools', JSON.stringify([{ name: 'Site', product: 'Status', address: 'https://site.example/', open: false }]));
 await mkdir(join(folder, specialist ? 'operations' : 'record'));
 await writeFile(bin, `#!/usr/bin/env node
const { readFileSync } = require('node:fs');
const { execFileSync } = require('node:child_process');
const session = readFileSync(0, 'utf8').match(/(?:manager|specialist)-[0-9T]+Z/)[0];
if (${mode !== 'silent'}) execFileSync(process.execPath, [process.env.RER_STARTER_RER, 'business', 'call', 'session.report',
 '--session', session, ...${JSON.stringify(progress)}, '--json']);
process.exitCode = ${exit};
`, { mode: 0o700 });
 const config = { folder, harness: fileURLToPath(new URL('..', import.meta.url)), settingsFile, node: process.execPath,
  agent: { kind: 'claude', bin }, rer, desktop: !specialist, env: { HOME: folder, PATH: `${dirname(process.execPath)}:/usr/bin:/bin`,
   RER_BUSINESS_STATE_DIR: business.directory, RER_BUSINESS_CREDENTIAL_DIR: join(business.directory, 'credentials') } };
 await writeFile(settingsFile, JSON.stringify(config));
 const work = specialist ? runSpecialists(config, [{ kind: 'check_down', id: 'one' }])
  : runPass(config, ['Owner request'], undefined, [], false, false);
 t.after(() => work.stop());
 assert.equal(await work.completed, exit);
 assert.equal(existsSync(lock), false);
 if (reports.length) {
  const day = reports[0].session.split('-')[1].slice(0, 8).replace(/^(....)(..)/, '$1-$2-');
  assert.equal(existsSync(join(folder, 'passes/account', day + '.json')), false);
  const log = await readFile(join(folder, 'passes/account/publish.log'), 'utf8');
  const runs = log.trim().split('\n').map(line => JSON.parse(line)).filter(row => 'exit' in row);
  assert.deepEqual(runs.map(row => [row.pass, row.exit]), [[reports[0].session, exit]]);
 }
 return { reports, folder };
}

test('the locked runner ends only its own reported pass, leaving tool data and the account alone', async t => {
 for (const specialist of [false, true]) {
  const { reports, folder } = await scheduled(t, { specialist, exit: specialist ? 9 : 0 });
  assert.deepEqual(reports.map(row => row.state), specialist ? ['started', 'stopped'] : ['working', 'finished']);
  const [progress, end] = reports;
  assert.equal(progress.session.split('-')[0], specialist ? 'specialist' : 'manager');
  assert.equal(Boolean(progress.tools), !specialist);
  assert.deepEqual(end, { session: progress.session, state: end.state, words: end.words, locked: true });
  assert.equal(existsSync(join(folder, 'passes/session-errors.log')), false);
 }
});

test('Stop, an absent or closed session and a refused close never replay a pass or issue another write', async t => {
 for (const mode of ['silent', 'closed', 'stopped', 'refused']) {
  const { reports, folder } = await scheduled(t, { mode });
  assert.deepEqual(reports.map(row => row.state), mode === 'silent' ? [] : mode === 'refused' ? ['working', 'finished'] : ['working']);
  if (mode === 'refused') {
   const error = await readFile(join(folder, 'passes/session-errors.log'), 'utf8');
   assert.ok(error.includes(reports[0].session));
   assert.doesNotMatch(error, /Private refusal detail/);
  }
 }
});
