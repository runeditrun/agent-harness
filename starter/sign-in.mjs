import { execFile, spawn } from 'node:child_process';
import { childEnv, primaryAgent } from './processes.mjs';

// What the desktop's own agent says of its sign-in, without a model session: 'no', nobody is signed in; 'works', its
// provider just answered for a plan on that sign-in; 'unproven', somebody is signed in and only a session can show whether
// it works. The program reads its own sign-in: nothing here opens a stored credential, and no account is named or kept.
export async function askSignIn(config, toldAt) {
 return primaryAgent(config).kind === 'codex' ? await askCodex(config) : await askClaude(config, toldAt);
}

function run(config, args, input) {
 return new Promise(resolve => {
  const child = execFile(primaryAgent(config).bin, args, { cwd: config.folder, env: childEnv(config), timeout: 20_000, maxBuffer: 4_000_000 },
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
async function askClaude(config, toldAt) {
 const status = await run(config, ['auth', 'status']);
 if (!status.ok) return 'no';
 const { authMethod, subscriptionType, loginExpiresAt } = parse(status.stdout);
 if (authMethod !== 'claude.ai' || !subscriptionType || subscriptionType === 'free' || loginExpiresAt === undefined
  || Date.now() < toldAt + repeatMs) return 'unproven';
 const { stdout } = await run(config, ['-p', '--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose',
  '--strict-mcp-config', '--no-session-persistence', '--settings', quiet],
 JSON.stringify({ type: 'control_request', request_id: 'usage', request: { subtype: 'get_usage', skip_behaviors: true } }) + '\n');
 const usage = stdout.split('\n').map(parse).find(row => row.type === 'control_response')?.response?.response;
 return Array.isArray(usage?.rate_limits?.limits) ? 'works' : 'unproven';
}

// `codex login status` also says yes on a sign-in that has ended. Codex's app server reads the plan's limits from OpenAI each
// time, and answers an error for a sign-in that is refused or an API key. It drops a question whose input has already closed.
async function askCodex(config) {
 if (!(await run(config, ['login', 'status'])).ok) return 'no';
 const child = spawn(primaryAgent(config).bin, ['app-server'],
  { cwd: config.folder, env: childEnv(config), stdio: ['pipe', 'pipe', 'ignore'], timeout: 20_000 });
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
