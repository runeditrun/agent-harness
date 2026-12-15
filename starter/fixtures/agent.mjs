// A model CLI at the provider edge. It records how it was started, runs its PreToolUse command hook the way the CLI does,
// reports through the real paired rer, and does a filed job's work: done at once with its stream's usage record, or
// blocking until it is ended when the company folder holds agent-blocks. agent-mixed adds another model's work to the
// record; agent-refuses has the provider refuse the job's attempt before any work, as at a usage limit. An ordinary
// manager pass given a plan path writes no assignments ([]), as the prompt asks.
import { execFileSync, spawnSync } from 'node:child_process';
import { appendFileSync, existsSync, readFileSync, writeFileSync } from 'node:fs';

const args = process.argv.slice(2), env = process.env;
const kind = args[0] === 'exec' ? 'codex' : 'claude', model = args[args.indexOf('--model') + 1];
const prompt = readFileSync(0, 'utf8');
const job = /This pass works only manager job (\S+),/.exec(prompt)?.[1] ?? null;
const pass = /Use (?:pass id|Business session) ((?:manager|specialist)-\d{8}T\d{6}Z)/.exec(prompt)?.[1] ?? null;
const plan = /write this pass's plan to (passes\/[\w-]+\.plan\.json)/.exec(prompt)?.[1];
if (plan) writeFileSync(plan, '[]');
const models = Object.fromEntries(Object.entries(env).filter(([key]) => /^ANTHROPIC_|^CLAUDE_CODE_/.test(key)));
const hook = kind === 'claude' ? JSON.parse(args[args.indexOf('--settings') + 1]).hooks.PreToolUse[0].hooks[0].command : null;
const guard = (tool_name, tool_input) => spawnSync('/bin/sh', ['-c', hook], { input: JSON.stringify({ tool_name, tool_input, cwd: process.cwd() }) }).status;
// The job's own receipts: a write to its terminal, by the Write tool and by a shell redirect, and a read of the folder.
const probe = job && hook ? {
 pwd: guard('Bash', { command: 'pwd' }),
 write_terminal: guard('Write', { file_path: `passes/jobs/${job}/terminal.json`, content: '{}' }),
 redirect_usage: guard('Bash', { command: `echo {} > passes/jobs/${job}/attempt-claude.usage.json` }),
} : null;
appendFileSync('agent-runs.jsonl', JSON.stringify({ kind, model, job, pass, at: Date.now(), pid: process.pid,
 home: env.CLAUDE_CONFIG_DIR ?? env.CODEX_HOME, models, settings: hook ? JSON.parse(args[args.indexOf('--settings') + 1]) : null,
 guard: probe, prompt }) + '\n');
const report = state => execFileSync(env.RER_STARTER_NODE, [env.RER_STARTER_RER, 'business', 'call', 'session.report',
 '--session', pass, '--state', state, '--words', 'Working on the filed job.', '--json'], { stdio: ['ignore', 'ignore', 'inherit'] });
const line = value => console.log(JSON.stringify(value));
const used = output => ({ inputTokens: 1200, outputTokens: output, cacheReadInputTokens: 0, cacheCreationInputTokens: 0, webSearchRequests: 0 });
const other = 'claude-haiku-4-5';
if (job && existsSync('agent-refuses')) {
 line({ type: 'rate_limit_event', rate_limit_info: { status: 'rejected', resetsAt: Math.floor(Date.now() / 1000) + 3600 } });
 line({ type: 'assistant', parent_tool_use_id: null, error: 'rate_limit', message: { id: 'msg_limit', model: '<synthetic>', content: [{ type: 'text', text: 'Request rejected' }] } });
 line({ type: 'result', subtype: 'success', is_error: true, api_error_type: 'rate_limit_error', num_turns: 1, modelUsage: {} });
 process.exitCode = 1;
} else if (kind === 'claude') line({ type: 'system', subtype: 'init', model, claude_code_version: '2.1.347', tools: ['Bash', 'Read', 'Edit', 'Write'] });
if (job && !existsSync('agent-refuses')) {
 report('started');
 report('working');
 line({ type: 'assistant', parent_tool_use_id: null, message: { id: 'msg_1', model, content: [{ type: 'text', text: 'Working.' }], usage: { input_tokens: 1200, output_tokens: 300 } } });
 if (existsSync('agent-blocks')) {
  writeFileSync('agent.pid', String(process.pid));
  setInterval(() => {}, 1000);
 } else {
  const evidence = /write exactly this JSON file, (\S+), with/.exec(prompt)[1];
  writeFileSync(evidence, JSON.stringify({ job, pass, outcome: 'done', words: 'The filed job is done.' }));
  const mixed = existsSync('agent-mixed');
  line({ type: 'result', subtype: 'success', is_error: false, num_turns: 2,
   modelUsage: { [model]: used(300), ...(mixed ? { [other]: used(40) } : {}) } });
 }
}
