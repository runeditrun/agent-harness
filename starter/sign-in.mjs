import { execFile, spawn } from 'node:child_process';
import { childEnv } from './processes.mjs';

// What these agent connections say of their sign-in, without a model session: 'no', nobody is signed in to any of them;
// 'works', a provider just answered for a plan on one; 'unproven', only a session can show whether one works. The program
// reads its own sign-in: nothing here opens a stored credential, and no account is named or kept.
export async function askSignIn(config, agents, toldAt) {
 const said = await Promise.all(agents.map(agent => agent.kind === 'claude' ? askClaude(config, agent, toldAt) : askCodex(config, agent)));
 return said.includes('works') ? 'works' : said.length && said.every(word => word === 'no') ? 'no' : 'unproven';
}

const binOf = ({ bin, kind }) => bin ?? kind;
const envOf = (config, { kind, home }) => ({ ...childEnv(config), ...home && { [kind === 'claude' ? 'CLAUDE_CONFIG_DIR' : 'CODEX_HOME']: home } });
function run(config, agent, args, input) {
 return new Promise(resolve => {
  const child = execFile(binOf(agent), args, { cwd: config.folder, env: envOf(config, agent), timeout: 20_000, maxBuffer: 4_000_000 },
   (error, stdout) => resolve({ ok: !error, stdout }));
  child.stdin?.on('error', () => {});
  child.stdin?.end(input);
 });
}
function parse(line) { try { return JSON.parse(line) ?? {}; } catch { return {}; } }

// `claude auth status` still says yes on a sign-in that has ended, so the plan's usage is read too (the Agent SDK's
// get_usage request): Anthropic answers it only for a sign-in that works. No prompt is sent, so no model can run. Claude Code
// repeats an answer up to a minute old without asking again; one from before the refusal has passed that after repeatMs.
// Versions before loginExpiresAt (2.1.318), API keys and accounts with no paid plan have no such answer.
const repeatMs = 90_000;
const quiet = JSON.stringify({ disableAllHooks: true, disableClaudeAiConnectors: true, syncClaudeAiPlugins: false });
async function askClaude(config, agent, toldAt) {
 const status = await run(config, agent, ['auth', 'status']);
 if (!status.ok) return 'no';
 const { authMethod, subscriptionType, loginExpiresAt } = parse(status.stdout);
 if (authMethod !== 'claude.ai' || !subscriptionType || subscriptionType === 'free' || loginExpiresAt === undefined
  || Date.now() < toldAt + repeatMs) return 'unproven';
 const { stdout } = await run(config, agent, ['-p', '--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose',
  '--strict-mcp-config', '--no-session-persistence', '--settings', quiet],
 JSON.stringify({ type: 'control_request', request_id: 'usage', request: { subtype: 'get_usage', skip_behaviors: true } }) + '\n');
 const usage = stdout.split('\n').map(parse).find(row => row.type === 'control_response')?.response?.response;
 return Array.isArray(usage?.rate_limits?.limits) ? 'works' : 'unproven';
}

// `codex login status` also says yes on a sign-in that has ended. Codex's app server reads the plan's limits from OpenAI each
// time, and answers an error for a sign-in that is refused or an API key. It drops a question whose input has already closed.
// Under the seal Codex starts only as the pool starts it (agent_pool.py), so there a session shows it.
async function askCodex(config, agent) {
 if (process.env.STARTER_SEALED) return 'unproven';
 if (!(await run(config, agent, ['login', 'status'])).ok) return 'no';
 const child = spawn(binOf(agent), ['app-server'],
  { cwd: config.folder, env: envOf(config, agent), stdio: ['pipe', 'pipe', 'ignore'], timeout: 20_000 });
 child.stdin.on('error', () => {});
 child.stdin.write([{ method: 'initialize', id: 0, params: { clientInfo: { name: 'rer-starter', title: 'Run Edit Run', version: '1' } } },
  { method: 'initialized' }, { method: 'account/rateLimits/read', id: 1 }].map(row => JSON.stringify(row) + '\n').join(''));
 return new Promise(resolve => {
  let text = '';
  child.once('error', () => resolve('unproven'));
  child.stdout.on('data', chunk => {
   text += chunk;
   const lines = text.split('\n');
   text = lines.pop();
   const answer = lines.map(parse).find(row => row.id === 1);
   if (answer) { resolve(answer.result?.rateLimits ? 'works' : 'unproven'); child.stdin.end(); }
  });
  child.once('close', () => resolve('unproven'));
 });
}
