import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { once } from 'node:events';
import { chmod, mkdir, mkdtemp, readFile, readdir, rename, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { businessFixture, rer } from './fixtures/business.mjs';
import { nextWork } from './wakes.mjs';

const harness = fileURLToPath(new URL('..', import.meta.url));
const job = 'tool-trial-1', model = 'claude-opus-5-5';
const choice = (listing, words) => ({ listing, words, reason: 'chosen', version: '1.0.0', source_revision: 'a'.repeat(40) });

// A synthetic company with one named job filed by the operator's door on a connection its settings save, an open ordinary
// job, a queued owner answer and a tool event. Only the model CLIs and the Business are fakes; the starter, run-pass.sh,
// the pool, run-agent.sh and manager-job.py are real.
async function company(t, { close = 'accept', onWorking } = {}) {
 const root = await mkdtemp(join(tmpdir(), 'filed-job-'));
 const write = (name, text) => writeFile(join(root, name), text, { mode: 0o600 });
 const at = new Date().toISOString(), answer = { reason: 'owner_answer', at };
 const toolEvent = { reason: 'tool_event', seat: 'status editor', kind: 'check_down', id: 'incident', subject: 'monitor', at };
 const handover = { wake: [answer], sessions: [], wanted: [choice('uptime', 'Watch the site'), choice('oncall', 'Page me')], hand_off: [] };
 const business = await businessFixture(t, root, handover);
 const reports = [];
 business.report = args => {
  const { session, state } = args;
  reports.push({ session, state, stopped: business.mode === 'stopped' });
  const ok = { structuredContent: { session, state, reported_at: new Date().toISOString() } };
  if (state === 'started' || state === 'working') {
   handover.sessions = [...handover.sessions.filter(row => row.session !== session), { session, state }];
   if (state === 'working') onWorking?.(handover);
   return ok;
  }
  if (close === 'lost') return { httpStatus: 502 };
  if (close === 'hang') return new Promise(() => {});
  return ok;
 };
 await write('starter-wakes.json', JSON.stringify(nextWork(handover, {}, null).next));
 await write('starter-events.json', JSON.stringify({ seen: {}, pending: [toolEvent] }));
 await mkdir(join(root, 'record'));
 await write('record/manager-jobs.md', `# Manager jobs

## 2026-12-15T09:00:00Z · Check the status page copy
Read the status page and fix its footer.
`);
 await mkdir(join(root, 'bin'));
 for (const kind of ['claude', 'codex']) {
  await write(`bin/${kind}`, `#!/bin/bash\nexec ${JSON.stringify(process.execPath)} ${JSON.stringify(fileURLToPath(new URL('./fixtures/agent.mjs', import.meta.url)))} "$@"\n`);
  await chmod(join(root, 'bin', kind), 0o700);
 }
 const env = { HOME: root, PATH: '/usr/bin:/bin', RER_BUSINESS_STATE_DIR: business.directory };
 const claudeHome = join(root, 'claude-home');
 await write('starter.json', JSON.stringify({ folder: root, harness, node: process.execPath, rer, env, origin: business.origin,
  agent: [{ kind: 'codex', home: join(root, 'codex-home'), model: 'gpt-6.3-astra', bin: join(root, 'bin/codex') },
   { kind: 'claude', home: claudeHome, model, bin: join(root, 'bin/claude') }] }));
 const settings = JSON.parse(await readFile(join(root, 'starter.json'), 'utf8'));
 const [codexAgent, claudeAgent] = settings.agent;
 // The settings as a holder regenerates them, with these saved connections: whole, by one rename.
 const regenerate = async agent => {
  await write('starter.json.next', JSON.stringify({ ...settings, agent }));
  await rename(join(root, 'starter.json.next'), join(root, 'starter.json'));
 };
 const lifecycle = (args, input = '') => execFileSync('python3', ['-I', '-B', join(harness, 'skills', 'manage-on-schedule', 'manager-job.py'), ...args],
  { input, env: { PATH: '/usr/bin:/bin', RER_STARTER_SETTINGS: join(root, 'starter.json') }, stdio: ['pipe', 'pipe', 'ignore'] }).toString();
 // The operator's choice, from the connections the settings save.
 const [chosen] = JSON.parse(lifecycle(['choices']));
 lifecycle(['file', root, job, chosen.home, chosen.model, 'newtool'], 'Install the signed release the ordinary way and record it.\n');

 const services = [];
 const start = () => {
  const service = spawn(process.execPath, ['--import', new URL('./fixtures/short-poll.mjs', import.meta.url).href,
   join(harness, 'starter', 'main.mjs'), join(root, 'starter.json')], { env, stdio: ['ignore', 'pipe', 'pipe'] });
  const run = { service, output: '', exited: once(service, 'close') };
  service.stdout.on('data', chunk => { run.output += chunk; });
  service.stderr.on('data', chunk => { run.output += chunk; });
  services.push(run);
  return run;
 };
 t.after(async () => {
  for (const { service, exited } of services) {
   if (service.exitCode === null && service.signalCode === null) service.kill('SIGTERM');
   await exited;
  }
  await rm(root, { recursive: true, force: true });
 });
 const read = name => readFile(join(root, name), 'utf8');
 const json = async name => JSON.parse(await read(name));
 const runs = async () => (await read('agent-runs.jsonl').catch(() => '')).split('\n').filter(Boolean).map(line => JSON.parse(line));
 const until = async (check, run) => {
  while (!await check().catch(error => { if (error.code !== 'ENOENT' && !(error instanceof SyntaxError)) throw error; })) {
   if (run) assert.equal(run.service.exitCode, null, 'starter exited: ' + run.output);
   await delay(25, undefined, { signal: t.signal });
  }
 };
 const receipt = name => json(`passes/jobs/${job}/${name}.json`);
 const closes = () => reports.filter(row => row.state === 'finished' || row.state === 'stopped');
 return { root, business, handover, reports, closes, start, write, read, json, runs, until, receipt, answer, toolEvent, codexAgent, claudeAgent, regenerate, lifecycle };
}

const quietFor = async (c, run, ms) => {
 const before = (await c.runs()).length;
 await delay(ms);
 assert.deepEqual((await c.runs()).slice(before).map(row => `${row.kind} ${row.prompt.split('\n').slice(-2).join(' | ')}`), []);
 assert.equal(run.service.exitCode, null, run.output);
};

test('a filed job starts once, alone, on its one named connection, closes with its usage after the run, and holds its append', { timeout: 90_000 }, async t => {
 const c = await company(t, { onWorking: handover => { handover.wanted = [...handover.wanted, choice('newtool', 'Trial the new tool')]; } });
 // Another model doing work is a finding about the run, kept after it; it never holds the close.
 await c.write('agent-mixed', '');
 const first = c.start();
 await c.until(async () => (await c.receipt('terminal')).outcome, first);
 const terminal = await c.receipt('terminal');
 assert.equal(terminal.outcome, 'closed');
 assert.equal(terminal.remote.result, 'accepted');
 assert.deepEqual([terminal.usage.record, terminal.usage.read], [`passes/jobs/${job}/attempt-claude.usage.json`, 'verified']);
 assert.deepEqual([terminal.usage.finding.finding, terminal.usage.finding.requested, terminal.usage.finding.other_models],
  ['mixed', model, ['claude-haiku-4-5']]);
 assert.deepEqual(Object.keys(terminal.usage.finding.work).sort(), ['claude-haiku-4-5', model]);
 // Ordinary work waits for the job, then runs exactly as it would have: the owner's answer, then the tool event.
 await c.until(async () => (await c.runs()).length >= 3, first);
 const [ran, ...after] = await c.runs();
 assert.deepEqual([ran.kind, ran.model, ran.job, ran.home], ['claude', model, job, join(c.root, 'claude-home')]);
 // Every model it can pick is the named one, its helper tools are denied, and its command guard runs and keeps it out
 // of its own receipts.
 for (const name of ['ANTHROPIC_MODEL', 'ANTHROPIC_DEFAULT_HAIKU_MODEL', 'ANTHROPIC_SMALL_FAST_MODEL', 'CLAUDE_CODE_SUBAGENT_MODEL']) assert.equal(ran.models[name], model);
 assert.deepEqual(ran.settings.permissions.deny, ['Agent', 'Task', 'WebFetch', 'WebSearch']);
 assert.deepEqual(ran.guard, { pwd: 0, write_terminal: 2, redirect_usage: 2 });
 assert.ok(after.every(row => row.kind === 'codex' && row.job === null && row.at > Date.parse(terminal.at) - 1000));
 assert.doesNotMatch(ran.prompt, /owner_answer|monitor|status page copy/);
 assert.match(ran.prompt, /Install the signed release/);
 const ordinary = after.find(row => /starter woke this pass: .*owner_answer/.test(row.prompt));
 assert.doesNotMatch(ordinary.prompt, /tool choices changed|published release changed|Install the signed release/);
 assert.match(ordinary.prompt, new RegExp(`Manager job ${job} .* is closed\\. Never take it up`));
 // Nothing shows the appended row is the job's rather than the owner's: held, with the choices wake kept down.
 assert.equal((await c.receipt('hold')).result, 'append_unproven');
 assert.ok(!existsSync(join(c.root, 'passes', 'jobs', job, 'reconciled.json')));
 assert.deepEqual(c.closes().map(row => row.state), ['finished']);
 t.diagnostic(`one start: ${ran.kind} ${ran.model}, closed ${terminal.remote.reported_at}; then ${after.length} ordinary codex passes.`);

 await c.until(async () => (await c.json('starter-events.json')).pending.length === 0 && !existsSync(join(c.root, 'passes/.lock'))
  && !existsSync(join(c.root, 'passes/.specialist-lock')), first);
 first.service.kill('SIGTERM');
 await first.exited;
 const second = c.start();
 await quietFor(c, second, 3000);
 // The hold covers only the job's own post-job state: the owner's next, unrelated choice wakes a pass as usual.
 c.handover.wanted = [...c.handover.wanted, choice('status', 'Show the status page')];
 await c.until(async () => (await c.runs()).some(row => !row.job && /tool choices changed/.test(row.prompt)), second);
 assert.equal((await c.runs()).filter(row => row.job).length, 1);
 assert.equal(c.closes().length, 1);
});

test('Stop ends the running job whole and holds it silently; the job never starts again and queued work resumes', { timeout: 90_000 }, async t => {
 // The owner also chooses another tool while the job runs: that change is not the job's, so it wakes as usual. Only the
 // job's own tool, appended in the same read, is held.
 const c = await company(t, { onWorking: handover => { handover.wanted = [...handover.wanted, choice('status', 'Show the status page'), choice('newtool', 'Trial the new tool')]; } });
 await c.write('agent-blocks', '');
 const run = c.start();
 await c.until(() => c.read('agent.pid').then(Number), run);
 const agent = Number(await c.read('agent.pid'));
 // Nothing starts beside it, and the queued answer and tool event wait.
 await quietFor(c, run, 1500);
 assert.deepEqual((await c.json('starter-events.json')).pending.map(row => row.reason).sort(), ['owner_answer', 'tool_event']);

 c.business.mode = 'stopped';
 await c.until(async () => (await c.receipt('terminal')).reason === 'stopped', run);
 assert.throws(() => process.kill(agent, 0), { code: 'ESRCH' });
 const terminal = await c.receipt('terminal');
 assert.deepEqual([terminal.outcome, terminal.remote.result], ['held', 'not_sent']);
 assert.deepEqual([terminal.usage.read, terminal.usage.finding.finding, terminal.usage.finding.end.interrupted_by], ['unverified', 'incomplete', 'SIGTERM']);
 assert.equal(c.closes().length, 0);
 assert.ok(c.reports.every(row => !row.stopped));

 await rm(join(c.root, 'agent-blocks'));
 c.business.mode = 'running';
 await c.until(async () => (await c.json('starter-events.json')).pending.length === 0, run);
 await c.until(async () => (await c.runs()).length === 3, run);
 const passes = (await c.runs()).slice(1);
 assert.ok(passes.every(row => row.kind === 'codex' && !row.job));
 const ordinary = passes.find(row => /starter woke this pass: .*owner_answer/.test(row.prompt));
 assert.match(ordinary.prompt, /Business resumed/);
 assert.match(ordinary.prompt, /tool choices changed/);
 assert.equal((await c.receipt('hold')).result, 'append_unproven');
 await quietFor(c, run, 1500);
 assert.equal((await c.runs()).filter(row => row.job).length, 1);
 assert.equal(c.closes().length, 0);
});

test('a lost close is held unconfirmed and never sent again, across a restart', { timeout: 90_000 }, async t => {
 const c = await company(t, { close: 'lost' });
 const first = c.start();
 await c.until(async () => (await c.receipt('terminal')).outcome, first);
 const terminal = await c.receipt('terminal');
 assert.deepEqual([terminal.outcome, terminal.reason, terminal.remote.result], ['held', 'ack_lost', 'unconfirmed']);
 assert.deepEqual([terminal.usage.read, terminal.usage.finding.finding], ['verified', 'model_work']);
 assert.equal((await c.receipt('closing')).state, 'finished');
 await c.until(async () => (await c.runs()).length >= 3, first);
 await c.until(async () => (await c.json('starter-events.json')).pending.length === 0 && !existsSync(join(c.root, 'passes/.lock'))
  && !existsSync(join(c.root, 'passes/.specialist-lock')), first);
 first.service.kill('SIGTERM');
 await first.exited;
 const second = c.start();
 await quietFor(c, second, 3000);
 assert.equal((await c.runs()).filter(row => row.job).length, 1);
 assert.equal(c.closes().length, 1);
});

test('a close in flight when the starter dies is held ambiguous by the next starter, which ends the orphan and sends nothing', { timeout: 120_000 }, async t => {
 const c = await company(t, { close: 'hang' });
 const first = c.start();
 await c.until(async () => c.closes().length === 1, first);
 first.service.kill('SIGKILL');
 await first.exited;
 const { runner } = await c.receipt('dispatched');
 assert.doesNotThrow(() => process.kill(runner.pid, 0));
 const second = c.start();
 await c.until(async () => (await c.receipt('terminal')).outcome, second);
 const terminal = await c.receipt('terminal');
 assert.deepEqual([terminal.outcome, terminal.reason, terminal.remote.result, terminal.remote.sent], ['held', 'orphaned', 'unconfirmed', 'unknown']);
 assert.throws(() => process.kill(runner.pid, 0), { code: 'ESRCH' });
 await c.until(async () => (await c.runs()).length >= 3, second);
 assert.equal((await c.runs()).filter(row => row.job).length, 1);
 assert.equal(c.closes().length, 1);
});

test('a changed, repeated or removed connection never starts the job, and a refusal holds it: no other connection or model takes it', { timeout: 150_000 }, async t => {
 for (const [name, agents] of [
  ['an alias', c => [c.codexAgent, { ...c.claudeAgent, model: 'opus' }]],
  ['a repeated home', c => [c.codexAgent, c.claudeAgent, { ...c.claudeAgent }]],
  ['a removed home', c => [c.codexAgent]],
 ]) {
  const c = await company(t);
  await c.regenerate(agents(c));
  const run = c.start();
  await c.until(async () => (await c.json('starter-events.json')).pending.length === 0 && (await c.runs()).length >= 2, run);
  const runs = await c.runs();
  assert.ok(runs.every(row => row.kind === 'codex' && row.job === null && !/Install the signed release/.test(row.prompt)), name);
  assert.deepEqual(await readdir(join(c.root, 'passes', 'jobs', job)), ['filing.json'], name);
  assert.deepEqual(JSON.parse(c.lifecycle(['status', c.root])).jobs.map(row => row.state), ['unbound'], name);
  const ordinary = runs.find(row => /starter woke this pass: .*owner_answer/.test(row.prompt));
  assert.match(ordinary.prompt, new RegExp(`Manager job ${job} runs only in its own pass\\. Leave it, with the newtool tool it sets up,`), name);
  run.service.kill('SIGTERM');
  await run.exited;
 }

 const c = await company(t);
 await c.write('agent-refuses', '');
 const run = c.start();
 await c.until(async () => (await c.receipt('terminal')).outcome, run);
 const terminal = await c.receipt('terminal');
 assert.deepEqual([terminal.outcome, terminal.reason, terminal.local.exit, terminal.remote.result], ['held', 'refused_before_work', 76, 'not_sent']);
 assert.deepEqual([terminal.usage.read, terminal.usage.finding.finding, terminal.usage.finding.synthetic_messages], ['verified', 'bookkeeping_only', 1]);
 assert.ok((await c.json('passes/.agent-limits.json'))['claude:' + join(c.root, 'claude-home')] > Date.now() / 1000);
 await c.until(async () => (await c.json('starter-events.json')).pending.length === 0, run);
 await quietFor(c, run, 1500);
 const runs = await c.runs();
 assert.deepEqual(runs.filter(row => row.job).map(row => [row.kind, row.model]), [['claude', model]], 'one attempt, never replayed');
 assert.ok(runs.slice(1).every(row => row.kind === 'codex' && row.job === null));
 assert.equal(c.closes().length, 0);
});

test('a filing names only a saved connection, and one whose connection is gone never runs or enters ordinary intake; regenerated with it again, it runs once', { timeout: 90_000 }, async t => {
 const c = await company(t);
 // A filing grants nothing: an alias, an unsaved home or a Codex home is refused and leaves nothing.
 for (const [home, chosen] of [[c.claudeAgent.home, 'opus'], [join(c.root, 'other-claude-home'), model], [c.codexAgent.home, model]]) {
  assert.throws(() => c.lifecycle(['file', c.root, 'other-job', home, chosen], 'Another text.\n'));
 }
 assert.ok(!existsSync(join(c.root, 'passes', 'jobs', 'other-job', 'filing.json')));
 // A holder start regenerates the settings without that home (it read as signed out) between filing and dispatch.
 await c.regenerate([c.codexAgent]);
 const first = c.start();
 await c.until(async () => (await c.json('starter-events.json')).pending.length === 0 && (await c.runs()).length >= 2
  && !existsSync(join(c.root, 'passes/.lock')) && !existsSync(join(c.root, 'passes/.specialist-lock')), first);
 first.service.kill('SIGTERM');
 await first.exited;
 const second = c.start();
 await quietFor(c, second, 2000);
 const ordinary = await c.runs();
 assert.ok(ordinary.every(row => !row.job && !/Install the signed release/.test(row.prompt)));
 assert.match(ordinary.find(row => /starter woke this pass: .*owner_answer/.test(row.prompt)).prompt,
  new RegExp(`Manager job ${job} runs only in its own pass\\. Leave it, with the newtool tool it sets up,`));
 assert.doesNotMatch(await c.read('record/manager-jobs.md'), /Install the signed release/);
 assert.ok(!existsSync(join(c.root, 'passes', 'jobs', job, 'dispatched.json')));
 assert.deepEqual(JSON.parse(c.lifecycle(['status', c.root])).jobs.map(row => row.state), ['unbound']);
 assert.match(first.output, new RegExp(`Filed manager job ${job} waits: the settings do not save`));

 // A later regeneration saves the same connection again, in the holder's own order: the job runs once, alone, and a
 // further restart starts nothing of it.
 await c.regenerate([c.claudeAgent, c.codexAgent]);
 await c.until(async () => (await c.receipt('terminal')).outcome, second);
 assert.equal((await c.receipt('terminal')).remote.result, 'accepted');
 const ran = (await c.runs()).filter(row => row.job);
 assert.deepEqual(ran.map(row => [row.kind, row.model, row.home]), [['claude', model, join(c.root, 'claude-home')]]);
 assert.match(ran[0].prompt, /Install the signed release/);
 // A filing is never replaced: a second filing on its saved connection is refused and changes nothing.
 const filed = await c.read(`passes/jobs/${job}/filing.json`);
 assert.throws(() => c.lifecycle(['file', c.root, job, c.claudeAgent.home, model, 'newtool'], 'Another text.\n'));
 assert.equal(await c.read(`passes/jobs/${job}/filing.json`), filed);
 await c.until(async () => !existsSync(join(c.root, 'passes/.lock')) && !existsSync(join(c.root, 'passes/.specialist-lock')), second);
 second.service.kill('SIGTERM');
 await second.exited;
 await quietFor(c, c.start(), 2000);
 assert.equal((await c.runs()).filter(row => row.job).length, 1);
 assert.equal(c.closes().length, 1);
});
