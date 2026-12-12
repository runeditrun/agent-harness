import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import { once } from 'node:events';
import { mkdir, mkdtemp, readFile, realpath, rm, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { businessFixture, rer } from './fixtures/business.mjs';
import { startSetup, takeLock } from './processes.mjs';

test('setup attributes replies to each selected agent across home and provider changes', async t => {
 const folder = await realpath(await mkdtemp(join(tmpdir(), 'starter-setup-pool-')));
 t.after(() => rm(folder, { recursive: true, force: true }));
 const bin = join(folder, 'provider');
 const agent = ['codex', 'codex', 'claude'].map((kind, i) => ({ kind, bin, home: join(folder, 'home-' + i), model: 'chosen' }));
 const env = { HOME: folder, PATH: `${dirname(process.execPath)}:/usr/bin:/bin`,
  RER_AGENT_KIND: 'claude', RER_AGENT_BIN: 'stale', RER_AGENT_MODEL: 'stale' };
 const config = { folder, harness: fileURLToPath(new URL('..', import.meta.url)), settingsFile: join(folder, 'starter.json'),
  agent, env, node: process.execPath, rer, origin: 'https://business.invalid' };
 await writeFile(config.settingsFile, JSON.stringify(config), { mode: 0o600 });
 await writeFile(bin, `#!/usr/bin/env node
const { appendFileSync, readFileSync } = require('node:fs');
readFileSync(0);
const { CODEX_HOME, CLAUDE_CONFIG_DIR, RER_AGENT_KIND, RER_AGENT_BIN, RER_AGENT_MODEL, RER_STARTER_SETTINGS } = process.env;
appendFileSync('attempts', JSON.stringify({ CODEX_HOME, CLAUDE_CONFIG_DIR, RER_AGENT_KIND,
 RER_AGENT_BIN, RER_AGENT_MODEL, RER_STARTER_SETTINGS }) + '\\n');
if (process.argv[2] === 'exec') {
 console.log(JSON.stringify({ type: 'turn.failed', error: { code: 'usage_limit_reached' } }));
 process.exitCode = 1;
}
`, { mode: 0o700 });
 const setup = startSetup(config, 'setup-test', [], await takeLock(config));
 assert.equal(await setup.completed, 0);
 const attempts = (await readFile(join(folder, 'attempts'), 'utf8')).trim().split('\n').map(line => JSON.parse(line));
 assert.deepEqual(attempts, [
  { CODEX_HOME: agent[0].home, RER_AGENT_KIND: 'codex' },
  { CODEX_HOME: agent[1].home, RER_AGENT_KIND: 'codex' },
  { CLAUDE_CONFIG_DIR: agent[2].home, RER_AGENT_KIND: 'claude' },
 ]);
});

test('a manager tries Codex first and skips both limited homes on a later wake after restart', { timeout: 60_000 }, async t => {
 const root = await realpath(await mkdtemp(join(tmpdir(), 'starter-agent-pool-')));
 let service, exited, output;
 const stop = async () => {
  if (!service) return;
  service.kill('SIGTERM');
  const status = await exited;
  service = undefined;
  return status;
 };
 t.after(async () => {
  try { await stop(); } finally { await rm(root, { recursive: true, force: true }); }
 });

 const firstWake = { reason: 'owner_answer', at: new Date().toISOString() };
 const handover = { wake: [firstWake], sessions: [{ session: 'setup-done', state: 'finished' }], wanted: [], hand_off: [] };
 const business = await businessFixture(t, root, handover);
 const resetsAt = Math.floor(Date.now() / 1000) + 3600;
 const session_id = '3c358acd-4f79-47fe-a002-0d002d230446';
 const rejected = [
  { type: 'rate_limit_event', rate_limit_info: { status: 'rejected', resetsAt, rateLimitType: 'five_hour' }, session_id },
  { type: 'assistant', message: { id: 'msg_rate_limit', type: 'message', role: 'assistant', model: '<synthetic>',
   content: [{ type: 'text', text: 'Request rejected' }] }, parent_tool_use_id: null, error: 'rate_limit', session_id },
 ];
 const agents = [
  { kind: 'claude', bin: join(root, 'claude'), home: join(root, 'claude-home'), model: 'opus' },
  { kind: 'codex', bin: join(root, 'codex'), home: join(root, 'codex-home'), model: 'custom-model' },
  { kind: 'claude', bin: join(root, 'claude-next'), home: join(root, 'claude-next-home'), model: 'opus' },
 ];
 const path = name => join(root, name);
 await Promise.all(agents.map(async ({ kind, bin, home }) => {
  await mkdir(home);
  const limited = home !== agents[2].home;
  const events = kind === 'codex'
   ? [{ type: 'turn.failed', error: { code: 'usage_limit_reached', resets_at: resetsAt } }]
   : limited ? rejected : [{ type: 'result', is_error: false }];
  await writeFile(bin, `#!/usr/bin/env node
const { appendFileSync, existsSync, readFileSync } = require('node:fs');
const kind = ${JSON.stringify(kind)};
const prompt = readFileSync(0, 'utf8');
const home = kind === 'claude' ? process.env.CLAUDE_CONFIG_DIR : process.env.CODEX_HOME;
appendFileSync('agent-attempts.jsonl', JSON.stringify({
 kind, prompt, home, args: process.argv.slice(2), locked: existsSync('passes/.lock'), replyKind: process.env.RER_AGENT_KIND,
}) + '\\n');
for (const event of ${JSON.stringify(events)}) console.log(JSON.stringify(event));
if (!${limited}) require('node:fs').writeFileSync(prompt.match(/passes\\/[\\w-]+\\.plan\\.json/)[0], '[]');
process.exitCode = ${limited} ? 1 : 0;
`, { mode: 0o700 });
 }));
 await writeFile(path('pass.env'), "export CLAUDE_CONFIG_DIR='./stale-claude-home' CODEX_HOME='./stale-codex-home'\n", { mode: 0o600 });
 const harness = fileURLToPath(new URL('..', import.meta.url));
 const settings = path('starter.json');
 const env = { HOME: root, PATH: `${dirname(process.execPath)}:/usr/bin:/bin`, RER_BUSINESS_STATE_DIR: business.directory };
 await writeFile(settings, JSON.stringify({ folder: root, harness, agent: agents, env, node: process.execPath, rer, origin: business.origin }), { mode: 0o600 });
 const start = () => {
  service = spawn(process.execPath, ['--import', new URL('./fixtures/short-poll.mjs', import.meta.url).href,
   join(harness, 'starter', 'main.mjs'), settings], { env, stdio: ['ignore', 'pipe', 'pipe'] });
  output = '';
  service.stdout.on('data', chunk => { output += chunk; });
  service.stderr.on('data', chunk => { output += chunk; });
  exited = once(service, 'close');
 };
 const attempts = async () => {
  const lines = await readFile(path('agent-attempts.jsonl'), 'utf8').catch(error => {
   if (error.code === 'ENOENT') return '';
   throw error;
  });
  return lines.split('\n').slice(0, -1).map(line => JSON.parse(line));
 };
 const until = async check => {
  while (!await check()) {
   assert.equal(service.exitCode, null, 'starter exited before the expected wake: ' + output);
   await delay(25, undefined, { signal: t.signal });
  }
 };
 const handoverPolls = () => business.calls.filter(call => call.tool === 'read_handover').length;
 const completedPass = async count => {
  await until(async () => (await attempts()).length >= count);
  await until(() => stat(path('passes/.lock')).then(() => false, error => {
   if (error.code === 'ENOENT') return true;
   throw error;
  }));
  // Let the starter observe the exit and acknowledge the wake before stopping the service.
  const afterExit = handoverPolls();
  await until(() => handoverPolls() >= afterExit + 2);
  return attempts();
 };

 start();
 const firstPass = await completedPass(3);
 assert.deepEqual(firstPass.map(attempt => attempt.kind), ['codex', 'claude', 'claude']);
 const [codex, claude, next] = firstPass;
 assert.equal(next.home, agents[2].home);
 assert.equal(claude.home, agents[0].home);
 assert.equal(codex.home, agents[1].home);
 assert.equal(codex.args[codex.args.indexOf('--model') + 1], agents[1].model);
 const passId = claude.prompt.match(/Use pass id (\S+)\./)?.[1];
 assert.ok(passId);
 assert.ok(codex.prompt.includes(passId));
 assert.ok(next.prompt.includes(passId));
 for (const attempt of firstPass) {
  assert.equal(attempt.locked, true);
  assert.equal(attempt.replyKind, attempt.kind);
  assert.ok(attempt.prompt.includes(JSON.stringify(firstWake)));
  assert.ok(attempt.args.every(arg => !arg.includes(JSON.stringify(firstWake))));
 }
 const hook = codex.args.find(arg => arg.startsWith('hooks.PreToolUse='))?.match(/command\s*=\s*("(?:\\.|[^"\\])*")/);
 assert.ok(hook, 'Codex has a PreToolUse guard');
 const toolStatus = command => spawnSync('/bin/bash', ['-c', JSON.parse(hook[1])], {
  cwd: root, env, input: JSON.stringify({ tool_name: 'exec_command', tool_input: { command, workdir: root } }),
 }).status;
 assert.equal(toolStatus('pwd'), 0);
 assert.equal(toolStatus('touch pass.env'), 2);

 assert.deepEqual(await stop(), [0, null]);
 const nextWake = { reason: 'new_work', at: new Date().toISOString() };
 handover.wake.push(nextWake);
 start();
 const allAttempts = await completedPass(4);
 assert.deepEqual(allAttempts.map(attempt => attempt.kind), ['codex', 'claude', 'claude', 'claude']);
 assert.ok(allAttempts[3].prompt.includes(JSON.stringify(nextWake)));
 assert.equal(allAttempts[3].home, agents[2].home);
 assert.equal(allAttempts[3].replyKind, 'claude');
 assert.ok(Date.now() / 1000 < resetsAt);
 assert.deepEqual(await stop(), [0, null]);
});
