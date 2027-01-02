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
import { startSetup, takeSetupLock } from './processes.mjs';
import { nextWork } from './wakes.mjs';
import { running } from './fixtures/running.mjs';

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
// Claude is tried first even when listed last (the harness runs on Claude); it and the first Codex home are at their limit.
if (process.argv[2] === '-p') {
 console.log(JSON.stringify({ type: 'rate_limit_event', rate_limit_info: { status: 'rejected', rateLimitType: 'five_hour' } }));
 console.log(JSON.stringify({ type: 'assistant', message: { role: 'assistant', content: [{ type: 'text', text: 'Request rejected' }] }, parent_tool_use_id: null, error: 'rate_limit' }));
 process.exitCode = 1;
} else if (CODEX_HOME.endsWith('home-0')) {
 console.log(JSON.stringify({ type: 'turn.failed', error: { code: 'usage_limit_reached' } }));
 process.exitCode = 1;
}
`, { mode: 0o700 });
 const setup = startSetup(config, 'setup-test', [], await takeSetupLock(config));
 assert.equal(await setup.completed, 0);
 const attempts = (await readFile(join(folder, 'attempts'), 'utf8')).trim().split('\n').map(line => JSON.parse(line));
 assert.deepEqual(attempts, [
  { CLAUDE_CONFIG_DIR: agent[2].home, RER_AGENT_KIND: 'claude' },
  { CODEX_HOME: agent[0].home, RER_AGENT_KIND: 'codex' },
  { CODEX_HOME: agent[1].home, RER_AGENT_KIND: 'codex' },
 ]);

 // A company connected with Codex alone still gets its manager: Codex takes the scheduled session no Claude connection can.
 await writeFile(config.settingsFile, JSON.stringify({ ...config, agent: agent[1] }), { mode: 0o600 });
 const session = spawnSync('python3', ['-I', join(config.harness, 'starter/agent_pool.py'), config.settingsFile, join(folder, 'passes/manager'),
  '--', '/bin/sh', '-c', 'cat; printf " %s" "$RER_AGENT_KIND" "$RER_AGENT_MODEL" "$RER_AGENT_EFFORT"'],
  { cwd: folder, env: { ...env, RER_SESSION_MODE: 'manager' }, input: 'brief' });
 assert.equal(session.status, 0, String(session.stderr));
 assert.equal(await readFile(join(folder, 'passes/manager-codex.log'), 'utf8'), 'brief codex chosen high');
});

test('a desktop manager may use its tools in setup and in a scheduled session', async t => {
 const folder = await realpath(await mkdtemp(join(tmpdir(), 'starter-desktop-')));
 t.after(() => rm(folder, { recursive: true, force: true }));
 const harness = fileURLToPath(new URL('..', import.meta.url)), settings = join(folder, 'starter.json'), bin = join(folder, 'claude');
 await writeFile(bin, '#!/bin/sh\ncat > /dev/null\nprintf "%s\\n" "$@" > "$PWD/args"\n', { mode: 0o700 });
 await mkdir(join(folder, 'passes'));
 const env = { HOME: folder, PATH: '/usr/bin:/bin', RER_SESSION_MODE: 'manager', RER_DESKTOP_AGENT: '1' };
 await writeFile(settings, JSON.stringify({ desktop: true, folder, harness, agent: { kind: 'claude', bin }, env }), { mode: 0o600 });
 const pass = ['--', '/bin/bash', join(harness, 'skills/manage-on-schedule/run-agent.sh'), folder, join(folder, 'record'), 'manager-1', '--pool'];
 for (const [name, command] of [['setup', ['--setup']], ['pass', pass]]) {
  const run = spawnSync('python3', ['-I', join(harness, 'starter/agent_pool.py'), settings, join(folder, 'passes', name), ...command],
   { cwd: folder, env, input: 'brief', detached: true });
  assert.equal(run.status, 0, name + String(run.stderr));
  const args = (await readFile(join(folder, 'args'), 'utf8')).split('\n');
  assert.equal(args[args.indexOf('--permission-mode') + 1], 'dontAsk', name);
  assert.ok(JSON.parse(args[args.indexOf('--settings') + 1]).permissions.allow.includes('Bash'), name);
 }
});

test('a desktop Codex may work in the company folder and use the web, under its guard, unless the owner set a limit in Codex', async t => {
 const folder = await realpath(await mkdtemp(join(tmpdir(), 'starter-desktop-codex-')));
 t.after(() => rm(folder, { recursive: true, force: true }));
 const harness = fileURLToPath(new URL('..', import.meta.url)), settings = join(folder, 'starter.json'), bin = join(folder, 'codex');
 // Stands in for Codex: its app server says what the owner set and which hooks it found, and `exec` keeps its arguments.
 await writeFile(bin, `#!/usr/bin/env python3
import json, sys
if sys.argv[1] == 'exec':
    sys.stdin.read()
    json.dump(sys.argv[1:], open('args', 'w'))
    sys.exit()
own = json.load(open('own'))
hooks = [{'key': 'flags:0', 'source': 'sessionFlags', 'enabled': True, 'currentHash': 'sha256:guard'}] if any('hooks.PreToolUse' in a for a in sys.argv) else []
hooks.append({'key': 'theirs:0', 'source': 'user', 'enabled': True, 'currentHash': 'sha256:theirs'})
for line in sys.stdin:
    row = json.loads(line)
    answer = {'config/read': {'config': {}, 'origins': {key: {} for key in own or []}}, 'hooks/list': {'data': [{'hooks': hooks}]}}.get(row['method'], {})
    if 'id' in row:
        print(json.dumps({'id': row['id'], **({'error': {}} if own is None else {'result': answer})}), flush=True)
`, { mode: 0o700 });
 await mkdir(join(folder, 'passes'));
 const env = { HOME: folder, PATH: '/usr/bin:/bin', RER_SESSION_MODE: 'manager', RER_DESKTOP_AGENT: '1' };
 await writeFile(settings, JSON.stringify({ desktop: true, folder, harness, agent: { kind: 'codex', bin }, env }), { mode: 0o600 });
 const pass = ['--', '/bin/bash', join(harness, 'skills/manage-on-schedule/run-agent.sh'), folder, join(folder, 'record'), 'manager-1', '--pool'];
 const open = ['sandbox_mode="workspace-write"', 'sandbox_workspace_write.network_access=true'], unasked = 'approval_policy="never"';
 for (const [name, command] of [['setup', ['--setup']], ['pass', pass]]) for (const [own, opened, quiet] of [
  [[], true, true], [['sandbox_workspace_write.exclude_slash_tmp'], true, true], [['approval_policy'], true, false],
  [['sandbox_mode'], false, true], [['sandbox_workspace_write.network_access'], false, true], [['permissions.mine.network.enabled'], false, true],
  [null, false, false]]) {
  await writeFile(join(folder, 'own'), JSON.stringify(own));
  const run = spawnSync('python3', ['-I', join(harness, 'starter/agent_pool.py'), settings, join(folder, 'passes', name), ...command],
   { cwd: folder, env, input: 'brief', detached: true });
  const args = JSON.parse(await readFile(join(folder, 'args'), 'utf8')), said = `${name} ${JSON.stringify(own)} ${run.stderr}`;
  assert.equal(run.status, 0, said);
  assert.deepEqual(open.map(setting => args.includes(setting)), [opened, opened], said);
  assert.equal(args.includes(unasked), quiet, said);
  assert.ok(!args.includes('danger-full-access') && !args.some(arg => arg.startsWith('--dangerously')), said);
  // Codex runs only a hook that is named as reviewed: the session's own guard, never another.
  assert.deepEqual(args.filter(arg => arg.startsWith('hooks.state')), name === 'pass' && own ? ['hooks.state={"flags:0"={trusted_hash="sha256:guard"}}'] : [], said);
 }
});

test('a desktop setup is told apart as held read-only by Codex only where Codex says so and the call it begins with was refused for it', async t => {
 const folder = await realpath(await mkdtemp(join(tmpdir(), 'starter-read-only-')));
 t.after(() => rm(folder, { recursive: true, force: true }));
 const harness = fileURLToPath(new URL('..', import.meta.url)), settings = join(folder, 'starter.json'), bin = join(folder, 'codex');
 // Stands in for Codex: its app server says which sandbox the owner set, and `exec` prints the events of a session.
 await writeFile(bin, `#!/usr/bin/env python3
import json, sys
if sys.argv[1] == 'exec':
    sys.stdin.read()
    print(open('events').read())
    sys.exit()
mode = open('mode').read()
for line in sys.stdin:
    row = json.loads(line)
    answer = {'config/read': {'config': {'sandbox_mode': mode}, 'origins': {'sandbox_mode': {}}}, 'hooks/list': {'data': [{'hooks': []}]}}.get(row['method'], {})
    if 'id' in row:
        print(json.dumps({'id': row['id'], 'result': answer}), flush=True)
`, { mode: 0o700 });
 await mkdir(join(folder, 'passes'));
 const env = { HOME: folder, PATH: '/usr/bin:/bin' };
 await writeFile(settings, JSON.stringify({ desktop: true, folder, harness, agent: { kind: 'codex', bin }, env }), { mode: 0o600 });
 const ran = (command, exit_code = 1) => ({ type: 'item.completed', item: { type: 'command_execution', command: `/bin/zsh -lc '${command}'`,
  aggregated_output: `EPERM: operation not permitted, chmod '${folder}/.rer-home'\n`, exit_code, status: exit_code ? 'failed' : 'completed' } });
 const first = ran('rer business call read_handover --json');
 for (const [mode, events, status] of [['read-only', [first], 81], ['workspace-write', [first], 0], ['read-only', [], 0],
  ['read-only', [ran('cat old.log # rer business call read_handover --json', 0)], 0], ['read-only', [first, ran('rer business call read_handover --json | tee log', 0)], 0]]) {
  await writeFile(join(folder, 'mode'), mode);
  await writeFile(join(folder, 'events'), events.map(event => JSON.stringify(event)).join('\n'));
  const run = spawnSync('python3', ['-I', join(harness, 'starter/agent_pool.py'), settings, join(folder, 'passes', 'setup-1'), '--setup'],
   { cwd: folder, env, input: 'brief', detached: true });
  assert.equal(run.status, status, `${mode} ${JSON.stringify(events)} ${run.stderr}`);
 }
});

test('a session cut in the middle by its limit goes on at once on the next connection, and with none left the next session is told', async t => {
 const folder = await realpath(await mkdtemp(join(tmpdir(), 'starter-cut-')));
 t.after(() => rm(folder, { recursive: true, force: true }));
 await mkdir(join(folder, 'passes'));
 const bin = join(folder, 'provider'), settings = join(folder, 'starter.json');
 const homes = ['one', 'two'].map(name => join(folder, name));
 const env = { HOME: folder, PATH: `${dirname(process.execPath)}:/usr/bin:/bin` };
 const connect = list => writeFile(settings, JSON.stringify({ folder, env, agent: list.map(home => ({ kind: 'claude', bin, home, model: 'chosen' })) }));
 // The first account works, then meets its limit; the second finishes.
 await writeFile(bin, `#!/usr/bin/env node
const { appendFileSync, readFileSync } = require('node:fs');
const home = process.env.CLAUDE_CONFIG_DIR, prompt = readFileSync(0, 'utf8');
appendFileSync(${JSON.stringify(join(folder, 'attempts'))}, JSON.stringify({ home, prompt }) + '\\n');
if (home.endsWith('one')) {
 console.log(JSON.stringify({ type: 'assistant', message: { role: 'assistant', content: [{ type: 'text', text: 'Working' }] } }));
 console.log(JSON.stringify({ type: 'result', is_error: true, num_turns: 46, usage: { output_tokens: 900 }, api_error_type: 'rate_limit_error', result: "You've hit your 5-hour limit" }));
 process.exitCode = 1;
}
`, { mode: 0o700 });
 const pool = fileURLToPath(new URL('./agent_pool.py', import.meta.url));
 const session = name => spawnSync('python3', ['-I', pool, settings, join(folder, 'passes', name), '--setup'], { cwd: folder, env, input: 'The work.', encoding: 'utf8' }).status;
 const attempts = async () => (await readFile(join(folder, 'attempts'), 'utf8')).trim().split('\n').map(line => JSON.parse(line));

 await connect(homes);
 assert.equal(session('first'), 0);
 const [cut, on] = await attempts();
 assert.deepEqual([cut.home, cut.prompt, on.home], [homes[0], 'The work.', homes[1]]);
 assert.ok(on.prompt.startsWith('The work.') && on.prompt.includes(join(folder, 'passes', 'first-claude.log')));

 await rm(join(folder, 'passes', '.agent-limits.json'));
 await connect([homes[0]]);
 // Not a failure of the helper, so it has a code of its own.
 assert.equal(session('second'), 80);
 await connect([homes[1]]);
 assert.equal(session('third'), 0);
 assert.equal(session('fourth'), 0);
 const [, , , told, after] = await attempts();
 assert.ok(told.prompt.includes(join(folder, 'passes', 'second-claude.log')) && !told.prompt.includes('first-claude.log'));
 assert.equal(after.prompt, 'The work.');
});

test('a connection nobody is signed in to is passed over, and with no other left the pool says so, not that it failed', async t => {
 const folder = await realpath(await mkdtemp(join(tmpdir(), 'starter-out-')));
 t.after(() => rm(folder, { recursive: true, force: true }));
 await mkdir(join(folder, 'passes'));
 const bin = join(folder, 'provider'), settings = join(folder, 'starter.json'), homes = ['one', 'two'].map(name => join(folder, name));
 const env = { HOME: folder, PATH: `${dirname(process.execPath)}:/usr/bin:/bin` };
 await writeFile(settings, JSON.stringify({ folder, env, agent: homes.map(home => ({ kind: 'claude', bin, home, model: 'chosen' })) }));
 await writeFile(bin, `#!/usr/bin/env node
const { appendFileSync, existsSync, readFileSync } = require('node:fs');
readFileSync(0);
const home = process.env.CLAUDE_CONFIG_DIR;
appendFileSync(${JSON.stringify(join(folder, 'attempts'))}, home.split('/').at(-1) + '\\n');
if (!existsSync(home + '-signed-in')) {
 console.log(JSON.stringify({ type: 'assistant', error: 'authentication_failed', message: { content: [{ type: 'text', text: 'Not logged in' }] } }));
 console.log(JSON.stringify({ type: 'result', is_error: true, num_turns: 1, usage: { output_tokens: 0 }, result: 'Not logged in' }));
 process.exitCode = 1;
}
`, { mode: 0o700 });
 const pool = fileURLToPath(new URL('./agent_pool.py', import.meta.url));
 const session = name => spawnSync('python3', ['-I', pool, settings, join(folder, 'passes', name), '--', bin], { cwd: folder, env: { ...env, RER_SESSION_MODE: 'manager' }, input: 'The work.' }).status;
 assert.equal(session('first'), 79);
 await writeFile(homes[1] + '-signed-in', '');
 assert.equal(session('second'), 0);
 await writeFile(homes[0] + '-signed-in', '');
 assert.equal(session('third'), 0);
 assert.deepEqual((await readFile(join(folder, 'attempts'), 'utf8')).trim().split('\n'), ['one', 'two', 'one', 'two', 'one']);
});

test('a scheduled session runs on the Claude connections in order, skips a limited home on a later wake after restart, goes to Codex once every Claude one is at its limit, and waits once all are', { timeout: 90_000 }, async t => {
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
  { kind: 'claude', bin: join(root, 'claude-next'), home: join(root, 'claude-next-home'), model: 'claude-next-model' },
 ];
 const path = name => join(root, name);
 await Promise.all(agents.map(async ({ kind, bin, home }) => {
  await mkdir(home);
  const refusal = kind === 'codex' ? [{ type: 'turn.failed', error: { code: 'usage_limit_reached', resets_at: resetsAt } }] : rejected;
  await writeFile(bin, `#!/usr/bin/env node
const { appendFileSync, existsSync, readFileSync } = require('node:fs');
const kind = ${JSON.stringify(kind)};
const prompt = readFileSync(0, 'utf8');
const home = kind === 'claude' ? process.env.CLAUDE_CONFIG_DIR : process.env.CODEX_HOME;
appendFileSync('agent-attempts.jsonl', JSON.stringify({
 kind, prompt, home, args: process.argv.slice(2), locked: existsSync('passes/.lock'), replyKind: process.env.RER_AGENT_KIND,
}) + '\\n');
const limited = ${home === agents[0].home} || existsSync(${JSON.stringify(kind === 'codex' ? 'codex-limited' : 'claude-limited')});
for (const event of limited ? ${JSON.stringify(refusal)} : [{ type: 'result', is_error: false }]) console.log(JSON.stringify(event));
process.exitCode = limited ? 1 : 0;
`, { mode: 0o700 });
 }));
 await writeFile(path('pass.env'), "export CLAUDE_CONFIG_DIR='./stale-claude-home' CODEX_HOME='./stale-codex-home'\n", { mode: 0o600 });
 const harness = fileURLToPath(new URL('..', import.meta.url));
 const settings = path('starter.json');
 // A company already running on this loop, so the wake starts a watch.
 const now = Date.now();
 await writeFile(path('starter-wakes.json'), JSON.stringify(running(nextWork({ ...handover, wake: [] }, {}, null, now).next, now)));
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
 const firstPass = await completedPass(2);
 // Claude always comes first: the second Claude connection takes it, on its own model, before the Codex one listed ahead of it.
 assert.deepEqual(firstPass.map(attempt => attempt.kind), ['claude', 'claude']);
 const [claude, next] = firstPass;
 assert.equal(next.home, agents[2].home);
 assert.equal(claude.home, agents[0].home);
 for (const attempt of firstPass) assert.deepEqual([attempt.args[attempt.args.indexOf('--model') + 1], attempt.args[attempt.args.indexOf('--effort') + 1]],
  [agents.find(agent => agent.home === attempt.home).model, 'high']);
 const routes = (await readFile(path('passes/routes.log'), 'utf8')).trim().split('\n').map(line => JSON.parse(line));
 assert.ok(routes.some(row => row.kind === 'claude' && row.model === 'claude-next-model' && row.effort === 'high'));
 assert.ok(routes.every(row => row.kind !== 'codex'));
 const passId = claude.prompt.match(/Use pass id (\S+)\./)?.[1];
 assert.ok(passId);
 assert.ok(next.prompt.includes(passId));
 for (const attempt of firstPass) {
  assert.equal(attempt.locked, true);
  assert.equal(attempt.replyKind, attempt.kind);
  assert.ok(attempt.prompt.includes(JSON.stringify(firstWake)));
  assert.ok(attempt.args.every(arg => !arg.includes(JSON.stringify(firstWake))));
 }
 const hook = JSON.parse(next.args[next.args.indexOf('--settings') + 1]).hooks.PreToolUse[0].hooks[0].command;
 assert.ok(hook, 'Claude has a PreToolUse guard');
 const toolStatus = command => spawnSync('/bin/bash', ['-c', hook], {
  cwd: root, env, input: JSON.stringify({ tool_name: 'exec_command', tool_input: { command, workdir: root } }),
 }).status;
 assert.equal(toolStatus('pwd'), 0);
 assert.equal(toolStatus('touch pass.env'), 2);

 assert.deepEqual(await stop(), [0, null]);
 const nextWake = { reason: 'new_work', at: new Date().toISOString() };
 handover.wake.push(nextWake);
 start();
 const allAttempts = await completedPass(3);
 assert.deepEqual(allAttempts.map(attempt => attempt.kind), ['claude', 'claude', 'claude']);
 assert.ok(allAttempts[2].prompt.includes(JSON.stringify(nextWake)));
 assert.equal(allAttempts[2].home, agents[2].home);
 assert.equal(allAttempts[2].replyKind, 'claude');
 assert.ok(Date.now() / 1000 < resetsAt);
 assert.deepEqual(await stop(), [0, null]);

 // The last Claude connection reaches its limit as well: the same session goes to Codex, and the owner has nothing to be told.
 const reports = [];
 business.report = args => { reports.push(args); return { structuredContent: args }; };
 await writeFile(path('claude-limited'), '');
 const codexWake = { reason: 'new_work', at: new Date().toISOString() };
 handover.wake.push(codexWake);
 start();
 const onCodex = (await completedPass(5)).slice(3);
 assert.deepEqual(onCodex.map(({ kind, home, replyKind }) => [kind, home, replyKind]),
  [['claude', agents[2].home, 'claude'], ['codex', agents[1].home, 'codex']]);
 assert.ok(onCodex[1].prompt.includes(JSON.stringify(codexWake)));
 assert.equal(onCodex[1].args[onCodex[1].args.indexOf('--model') + 1], 'custom-model');
 assert.deepEqual(reports, []);
 // Codex reaches its limit too: the starter waits and tells the owner once until when, instead of starting a session at every poll.
 await writeFile(path('codex-limited'), '');
 const lastWake = { reason: 'new_work', at: new Date().toISOString() };
 handover.wake.push(lastWake);
 await completedPass(6);
 const polled = handoverPolls();
 await until(() => handoverPolls() >= polled + 20);
 const sessions = new Set((await readFile(path('passes/routes.log'), 'utf8')).trim().split('\n').map(line => JSON.parse(line).session));
 assert.equal(sessions.size, 4, 'one session for each wake');
 assert.equal((await attempts()).length, 6);
 assert.deepEqual(reports.map(({ session, state }) => [session, state]), [[`agent-limits-${resetsAt}`, 'waiting']]);
 const resets = new Date(resetsAt * 1000).toISOString();
 assert.ok(reports[0].words.includes(`${resets.slice(0, 10)} at ${resets.slice(11, 16)} UTC`), reports[0].words);
 // Once a limit has passed the same wake starts by itself, on Claude again.
 await rm(path('claude-limited'));
 await writeFile(path('passes/.agent-limits.json'), JSON.stringify({ [`claude:${agents[0].home}`]: resetsAt, [`claude:${agents[2].home}`]: Date.now() / 1000 + 1, [`codex:${agents[1].home}`]: resetsAt }));
 const resumed = (await completedPass(7))[6];
 assert.deepEqual([resumed.kind, resumed.home], ['claude', agents[2].home]);
 assert.ok(resumed.prompt.includes(JSON.stringify(lastWake)));
 assert.deepEqual(await stop(), [0, null]);
});
