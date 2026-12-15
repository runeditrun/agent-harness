import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdir, mkdtemp, readFile, realpath, rm, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';

// The real pool and the real run-agent.sh; only the Claude CLI is a fake, at the provider edge.
const harness = fileURLToPath(new URL('..', import.meta.url));
const MODEL = 'claude-opus-5-5';
const OTHER = 'claude-haiku-4-5';
const fake = `#!/usr/bin/env node
const { appendFileSync, readFileSync, writeFileSync, writeSync } = require('node:fs');
const { spawn, spawnSync } = require('node:child_process');
const plan = JSON.parse(readFileSync(__filename + '.json', 'utf8'));
const args = process.argv.slice(2);
const codex = args[0] === 'exec';
const option = name => args.includes(name) ? args[args.indexOf(name) + 1] : undefined;
const settings = codex ? null : JSON.parse(option('--settings'));
const hook = settings?.hooks.PreToolUse[0].hooks[0].command;
const guard = command => spawnSync('/bin/bash', ['-c', hook], { input: JSON.stringify({ tool_name: 'Bash', tool_input: { command } }) }).status;
const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => /^(ANTHROPIC_|CLAUDE_|RER_|CODEX_)/.test(k)));
appendFileSync(plan.attempts, JSON.stringify({ kind: codex ? 'codex' : 'claude', home: process.env.CLAUDE_CONFIG_DIR, args, settings, env,
 prompt: readFileSync(0, 'utf8'), guard: hook ? { pwd: guard('pwd'), protected: guard('touch pass.env') } : null }) + '\\n');
process.on('SIGTERM', () => { writeFileSync(plan.attempts + '.term', String(process.pid)); process.exit(143); });
if (plan.stderr) writeSync(2, plan.stderr);
for (const line of codex ? plan.codexLines : plan.lines) writeSync(1, typeof line === 'string' ? line : JSON.stringify(line) + '\\n');
if (plan.holdOpen) {
 const holder = spawn('/bin/sleep', ['30'], { stdio: ['ignore', 'inherit', 'ignore'], detached: true });
 writeFileSync(plan.attempts + '.holder', String(holder.pid));
 holder.unref();
}
if (plan.selfKill) process.kill(process.pid, 'SIGKILL');
const finish = () => { process.exitCode = plan.exit ?? 0; };
if (plan.wait) { writeFileSync(plan.attempts + '.ready', String(process.pid)); setInterval(() => {}, 1000); }
else if (plan.forge) setTimeout(() => { appendFileSync(plan.forge, JSON.stringify(plan.forged) + '\\n'); finish(); }, 300);
else finish();
`;

const init = { type: 'system', subtype: 'init', model: MODEL, claude_code_version: '2.1.347', session_id: 'synthetic',
 tools: ['Bash', 'Read', 'Edit', 'Write', 'Glob', 'Grep'] };
const answer = (model, id = 'msg_1', extra = {}) => ({ type: 'assistant', parent_tool_use_id: null, session_id: 'synthetic',
 message: { id, model, role: 'assistant', content: [{ type: 'text', text: 'done' }], usage: { input_tokens: 10, output_tokens: 5 }, ...extra } });
const usage = (input, output) => ({ inputTokens: input, outputTokens: output, cacheReadInputTokens: 0, cacheCreationInputTokens: 0, webSearchRequests: 0 });
const result = (modelUsage, extra = {}) => ({ type: 'result', subtype: 'success', is_error: false, num_turns: 3,
 usage: { input_tokens: 10, output_tokens: 5 }, modelUsage, permission_denials: [], ...extra });
const worked = [init, answer(MODEL), result({ [MODEL]: usage(1000, 400) })];
const rejected = [
 { type: 'rate_limit_event', rate_limit_info: { status: 'rejected', resetsAt: Math.floor(Date.now() / 1000) + 3600 } },
 { type: 'assistant', message: { id: 'msg_rate_limit', model: '<synthetic>', content: [{ type: 'text', text: 'Request rejected' }] },
  parent_tool_use_id: null, error: 'rate_limit' },
 result({}, { is_error: true, api_error_type: 'rate_limit_error', num_turns: 1, usage: { input_tokens: 0, output_tokens: 0 } }),
];
const noise = { ANTHROPIC_MODEL: OTHER, ANTHROPIC_SMALL_FAST_MODEL: 'haiku', ANTHROPIC_DEFAULT_HAIKU_MODEL: OTHER,
 ANTHROPIC_DEFAULT_SONNET_MODEL: 'claude-sonnet-5-5', CLAUDE_CODE_SUBAGENT_MODEL: 'sonnet', CLAUDE_CODE_DISABLE_ADVISOR_TOOL: '0',
 RER_AGENT_ONLY: 'claude-sonnet-5-5', RER_AGENT_MODEL: 'stale', RER_AGENT_BIN: 'stale', RER_AGENT_KIND: 'codex',
 CLAUDE_CONFIG_DIR: '/stale-claude', CODEX_HOME: '/stale-codex', RER_STARTER_SETTINGS: '/stale.json' };

async function company(t, { connections, desktop } = {}) {
 const root = await realpath(await mkdtemp(join(tmpdir(), 'pool-only-')));
 t.after(() => rm(root, { recursive: true, force: true }));
 await mkdir(join(root, 'passes'));
 await mkdir(join(root, 'record'));
 const bin = join(root, 'claude');
 await writeFile(bin, fake, { mode: 0o700 });
 const home = join(root, 'claude-home');
 const agent = connections?.({ root, bin, home }) ?? [
  { kind: 'codex', bin, home: join(root, 'codex-home'), model: 'gpt-6.3-astra' },
  { kind: 'claude', bin, home, model: MODEL },
  { kind: 'claude', bin, home: join(root, 'claude-next-home'), model: MODEL },
 ];
 const settings = join(root, 'starter.json');
 await writeFile(settings, JSON.stringify({ folder: root, harness, agent, env: {}, ...(desktop ? { desktop: true } : {}) }));
 const attempts = join(root, 'attempts.jsonl');
 const env = { HOME: root, TMPDIR: root + '/', PATH: `${dirname(process.execPath)}:/usr/bin:/bin`, MANAGER_RUNNER_PID: String(process.pid) };
 const pass = 'manager-20261215T130000Z';
 const prefix = join(root, 'passes', '20261215T130000Z');
 const attempt = ['/bin/bash', join(harness, 'skills/manage-on-schedule/run-agent.sh'), root, join(root, 'record'), pass, '--pool'];
 const start = (plan, { only = ['claude', home, MODEL], extraEnv = {} } = {}) => {
  const mode = only ? ['--only', ...only, '--'] : ['--'];
  // A process group of its own, as the starter starts every pass (processes.mjs), so Stop reaches it the same way.
  const child = spawn('/usr/bin/python3', ['-I', join(harness, 'starter/agent_pool.py'), settings, prefix, ...mode, ...attempt],
   { cwd: root, env: { ...env, ...extraEnv }, stdio: ['pipe', 'ignore', 'pipe'], detached: true });
  t.after(() => { try { process.kill(-child.pid, 'SIGKILL'); } catch {} });
  let stderr = '';
  child.stderr.on('data', chunk => { stderr += chunk; });
  const done = once(child, 'close').then(([code]) => ({ code, stderr }));
  return writeFile(bin + '.json', JSON.stringify({ attempts, lines: [], codexLines: [], ...plan })).then(() => {
   child.stdin.end('Run one scheduled manager pass.');
   return { child, done };
  });
 };
 const run = async (plan, options) => (await start(plan, options)).done;
 const read = async name => JSON.parse(await readFile(join(root, name), 'utf8'));
 const recorded = async () => (await readFile(attempts, 'utf8').catch(() => '')).split('\n').filter(Boolean).map(l => JSON.parse(l));
 const finding = () => read('passes/20261215T130000Z-claude.usage.json');
 const exists = path => stat(join(root, path)).then(() => true, () => false);
 return { root, home, bin, attempts, prefix, start, run, read, recorded, finding, exists };
}

const gone = pid => { try { process.kill(pid, 0); return false; } catch (error) { return error.code === 'ESRCH'; } };

test('the named connection runs alone on its one model, guard kept, and its own usage record names that model', { timeout: 60_000 }, async t => {
 const c = await company(t);
 const forged = result({ [OTHER]: usage(5, 500) });
 const { code } = await c.run({ stderr: 'warning: noisy terminal\n',
  lines: [init, '\n', { type: 'unknown_future_event' }, answer(MODEL, 'msg_1'), answer(MODEL, 'msg_1'), answer(MODEL, 'msg_2'),
   result({ [MODEL]: usage(1200, 450), [OTHER]: usage(40, 0) })],
  forge: c.prefix + '-claude.log', forged }, { extraEnv: noise });
 assert.equal(code, 0);
 const [only, ...rest] = await c.recorded();
 assert.equal(rest.length, 0, 'no other connection, no retry');
 assert.equal(only.home, c.home);
 assert.equal(only.args[only.args.indexOf('--model') + 1], MODEL);
 assert.equal(only.args[only.args.indexOf('--setting-sources') + 1], '');
 assert.ok(only.args.includes('--strict-mcp-config') && only.args.includes('--no-session-persistence'));
 assert.ok(!only.args.some(arg => /fallback|advisor|json-schema/.test(arg)));
 for (const name of ['ANTHROPIC_MODEL', 'ANTHROPIC_DEFAULT_OPUS_MODEL', 'ANTHROPIC_DEFAULT_SONNET_MODEL', 'ANTHROPIC_DEFAULT_HAIKU_MODEL',
  'ANTHROPIC_SMALL_FAST_MODEL', 'CLAUDE_CODE_SUBAGENT_MODEL']) assert.equal(only.env[name], MODEL, name);
 assert.equal(only.env.CLAUDE_CODE_DISABLE_ADVISOR_TOOL, '1');
 assert.equal(only.env.CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK, '1');
 assert.equal(only.env.CLAUDE_CONFIG_DIR, c.home);
 assert.equal(only.env.CODEX_HOME, undefined);
 assert.equal(only.env.RER_AGENT_KIND, 'claude');
 for (const name of ['RER_AGENT_ONLY', 'RER_AGENT_MODEL', 'RER_AGENT_BIN', 'RER_STARTER_SETTINGS']) assert.equal(only.env[name], undefined, name);
 assert.deepEqual(only.settings.permissions, { deny: ['Agent', 'Task', 'WebFetch', 'WebSearch'] });
 assert.equal(only.settings.disableAllHooks, undefined);
 assert.deepEqual(only.guard, { pwd: 0, protected: 2 }, 'the command guard still runs and still refuses');
 assert.equal(only.prompt, 'Run one scheduled manager pass.');

 const found = await c.finding();
 assert.equal(found.finding, 'model_work');
 assert.equal(found.record, 'complete');
 assert.deepEqual(found.other_models, []);
 assert.deepEqual(Object.keys(found.work), [MODEL]);
 assert.equal(found.work[MODEL].output_tokens, 450);
 assert.equal(found.work[MODEL].messages, 2);
 assert.deepEqual(found.bookkeeping, { [OTHER]: { input_tokens: 40, output_tokens: 0, cache_read_tokens: 0, cache_write_tokens: 0, web_search_requests: 0 } });
 assert.deepEqual(found.init, { model: MODEL, version: '2.1.347', helper_tools_offered: [] });
 assert.equal(found.unparsed_lines, 1, 'the merged stderr line is noise, not evidence');
 assert.ok((await readFile(c.prefix + '-claude.log', 'utf8')).includes(JSON.stringify(forged)), 'the pass could write its log');
 assert.ok(!JSON.stringify(found).includes(c.root) && !JSON.stringify(found).includes('synthetic"'), 'redacted');
});

test('another model doing work is a finding after the run, never a refusal before it', { timeout: 60_000 }, async t => {
 const c = await company(t);
 const sub = { ...answer('claude-sonnet-5-5', 'msg_sub'), parent_tool_use_id: 'toolu_1' };
 const advised = answer(MODEL, 'msg_2', { usage: { input_tokens: 1, output_tokens: 1, iterations: [{ type: 'advisor_message', model: 'claude-fable-5-2', output_tokens: 30 }] } });
 const { code } = await c.run({ lines: [{ ...init, tools: ['Bash', 'Agent', 'WebSearch'] }, answer(MODEL), sub, advised,
  result({ [MODEL]: usage(900, 300), [OTHER]: usage(30, 12) })] });
 assert.equal(code, 0);
 const found = await c.finding();
 assert.equal(found.finding, 'mixed');
 assert.equal(found.record, 'complete');
 assert.deepEqual(found.other_models, ['claude-fable-5-2', 'claude-haiku-4-5', 'claude-sonnet-5-5']);
 assert.equal(found.subagent_messages, 1);
 assert.deepEqual(found.init.helper_tools_offered, ['Agent', 'WebSearch']);
 assert.equal((await c.recorded()).length, 1);
});

test('limits: a limited home is never dispatched, a refusal is recorded once and never replayed elsewhere', { timeout: 60_000 }, async t => {
 const c = await company(t);
 const key = 'claude:' + c.home;
 const before = await c.run({ lines: rejected, exit: 1 });
 assert.equal(before.code, 76, 'refused before work: nothing ran');
 assert.equal((await c.recorded()).length, 1, 'the other Claude and Codex connections are not tried');
 assert.ok((await c.read('passes/.agent-limits.json'))[key] > Date.now() / 1000);
 const found = await c.finding();
 assert.equal(found.finding, 'bookkeeping_only');
 assert.equal(found.synthetic_messages, 1);
 assert.deepEqual(found.work, {});

 await rm(c.prefix + '-claude.log');
 await rm(c.prefix + '-claude.usage.json');
 const limited = await c.run({ lines: worked });
 assert.equal(limited.code, 76);
 assert.equal((await c.recorded()).length, 1, 'still limited: not dispatched');
 assert.equal(await c.exists('passes/20261215T130000Z-claude.log'), false);

 const after = await company(t);
 const late = await after.run({ lines: [init, answer(MODEL), ...rejected.slice(0, 2),
  result({ [MODEL]: usage(100, 20) }, { is_error: true, api_error_type: 'rate_limit_error', num_turns: 2 })], exit: 1 });
 assert.equal(late.code, 1, 'refused after work: the attempt failed, and is not replayed');
 assert.equal((await after.recorded()).length, 1);
 assert.ok((await after.read('passes/.agent-limits.json'))['claude:' + after.home]);
 assert.equal((await after.finding()).finding, 'model_work');
});

test('refusal: a model refusal ends the attempt, and an ineligible connection is never dispatched', { timeout: 60_000 }, async t => {
 const c = await company(t);
 const refused = answer(MODEL, 'msg_1', { stop_reason: 'refusal' });
 const { code } = await c.run({ lines: [init, refused, result({ [MODEL]: usage(100, 3) }, { is_error: true })], exit: 1 });
 assert.equal(code, 1);
 assert.equal((await c.recorded()).length, 1);
 const found = await c.finding();
 assert.equal(found.model_refusals, 1);
 assert.equal(found.result.is_error, true);

 const cases = [
  ['an alias', ({ bin, home }) => [{ kind: 'claude', bin, home, model: 'opus' }]],
  ['a dated ID', ({ bin, home }) => [{ kind: 'claude', bin, home, model: MODEL + '-20261001' }]],
  ['a duplicate home', ({ bin, home }) => [{ kind: 'claude', bin, home, model: MODEL }, { kind: 'codex', bin, home, model: 'gpt-6.3-astra' }]],
  ['an unsaved home', ({ bin, root }) => [{ kind: 'claude', bin, home: join(root, 'elsewhere'), model: MODEL }]],
  ['a desktop connection', ({ bin, home }) => [{ kind: 'claude', bin, home, model: MODEL }], true],
 ];
 for (const [name, connections, desktop] of cases) {
  const d = await company(t, { connections, desktop });
  const { code, stderr } = await d.run({ lines: worked });
  assert.equal(code, 1, name);
  assert.match(stderr, /will not run the named connection alone/, name);
  assert.equal((await d.recorded()).length, 0, name);
  assert.equal(await d.exists('passes/20261215T130000Z-claude.log'), false, name);
 }
 const e = await company(t);
 for (const only of [['codex', e.home, MODEL], ['claude', 'relative-home', MODEL], ['claude', e.home, 'opus'], ['claude', e.home, 'claude-sonnet-5-5']]) {
  const { code } = await e.run({ lines: worked }, { only });
  assert.equal(code, 1, only.join(' '));
 }
 assert.equal((await e.recorded()).length, 0);
});

test('interruption: Stop reaches the attempt, and a lost or cut-off answer reads as incomplete', { timeout: 60_000 }, async t => {
 const c = await company(t);
 const { child, done } = await c.start({ lines: [init, answer(MODEL)], wait: true });
 const ready = c.attempts + '.ready';
 while (!await stat(ready).then(() => true, () => false)) await delay(20);
 process.kill(-child.pid, 'SIGTERM');  // Stop: the starter signals the pass's whole process group
 assert.equal((await done).code, 143);
 const pid = Number(await readFile(c.attempts + '.term', 'utf8'));
 assert.ok(gone(pid), 'the CLI ended');
 let found = await c.finding();
 assert.equal(found.finding, 'incomplete');
 assert.equal(found.end.interrupted_by, 'SIGTERM');
 assert.equal(found.work[MODEL].messages, 1);

 const killed = await company(t);
 assert.equal((await killed.run({ lines: [init, answer(MODEL), '{"type":"result","modelUs'], selfKill: true })).code, 137);
 found = await killed.finding();
 // run-agent.sh outlives the killed CLI and exits 137; the stream it leaves has no result, so it reads incomplete.
 assert.deepEqual([found.finding, found.record, found.end.exit, found.result], ['incomplete', 'incomplete', 137, null]);

 const lost = await company(t);
 assert.equal((await lost.run({ lines: [init, answer(OTHER)] })).code, 0);
 found = await lost.finding();
 assert.deepEqual([found.finding, found.record, found.result], ['mixed', 'incomplete', null], 'no result, yet another model worked');

 const unnamed = await company(t);
 assert.equal((await unnamed.run({ lines: [init, answer(MODEL), result({})] })).code, 0);
 found = await unnamed.finding();
 assert.deepEqual([found.finding, found.record], ['incomplete', 'complete'], 'the usage record must itself name the model');

 const held = await company(t);
 const started = Date.now();
 assert.equal((await held.run({ lines: worked, holdOpen: true })).code, 0);
 const holder = Number(await readFile(held.attempts + '.holder', 'utf8'));
 t.after(() => { try { process.kill(holder, 'SIGKILL'); } catch {} });
 assert.ok(Date.now() - started < 20_000, 'the pool does not wait for a descendant');
 found = await held.finding();
 assert.deepEqual([found.finding, found.end.output_held_open], ['incomplete', true]);
 process.kill(holder, 'SIGKILL');
});

test('an ordinary pass is unchanged: no pins, no tool removal, no finding, and the pool still moves on', { timeout: 60_000 }, async t => {
 const c = await company(t);
 const codexLines = [{ type: 'turn.failed', error: { code: 'usage_limit_reached' } }];
 const { code } = await c.run({ lines: rejected, codexLines, exit: 1 }, { only: null, extraEnv: noise });
 assert.equal(code, 76, 'every connection refused before work');
 const tried = await c.recorded();
 assert.deepEqual(tried.map(a => a.kind), ['codex', 'claude', 'claude'], 'Codex, then each Claude home, as before');
 for (const attempt of tried) {
  assert.equal(attempt.env.ANTHROPIC_MODEL, OTHER);
  assert.equal(attempt.env.CLAUDE_CODE_SUBAGENT_MODEL, 'sonnet');
  assert.equal(attempt.env.CLAUDE_CODE_DISABLE_ADVISOR_TOOL, '0');
  assert.equal(attempt.env.RER_AGENT_ONLY, undefined);
 }
 for (const attempt of tried.slice(1)) {
  assert.equal(attempt.settings.permissions, undefined);
  assert.deepEqual(attempt.guard, { pwd: 0, protected: 2 });
 }
 assert.equal(await c.exists('passes/20261215T130000Z-claude.usage.json'), false);
});
