// A starter with a setup agent whose final report reaches the Business at a moment the caller picks: during a starter poll,
// between the starter's read and its own close of the setup (late arrival), or never. Fakes only at the edges: the Business
// (rer, a report log in files) and the agent CLI. Each Business read can be held open after it has taken its view, so the order is exact, not timed.
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { chmod, mkdir, mkdtemp, readFile, rm, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';

const harness = fileURLToPath(new URL('../..', import.meta.url));
const rerSource = root => `import { appendFileSync, existsSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
const root = ${JSON.stringify(root)}, [, , , , tool, ...args] = process.argv, by = process.env.FAKE_BY ?? 'starter';
const arg = name => args[args.indexOf('--' + name) + 1];
const lines = name => existsSync(root + name) ? readFileSync(root + name, 'utf8').split('\\n').filter(Boolean).map(line => JSON.parse(line)) : [];
const pause = ms => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
appendFileSync(root + '/calls.jsonl', JSON.stringify({ tool, by }) + '\\n');
let out = { ok: true };
if (tool === 'read_handover') {
 let held = false;
 try { renameSync(root + '/hold', root + '/hold.taken'); held = true; } catch {}
 // The newest report in each session, newest first, as the Business gives it.
 const newest = new Map();
 for (const [index, row] of lines('/reports.jsonl').entries()) { newest.delete(row.session); newest.set(row.session, { state: row.state, report: String(index + 1) }); }
 const sessions = [...newest].reverse().map(([session, row]) => ({ session, ...row }));
 if (held) {
  writeFileSync(root + '/held', '');
  for (let i = 0; i < 1000 && !existsSync(root + '/release'); i++) pause(20);
  rmSync(root + '/release', { force: true });
 }
 out = { stopped: false, sessions, wake: [], hand_off: [], wanted: [], requests: JSON.parse(readFileSync(root + '/requests.json', 'utf8')) };
} else if (tool === 'session.report') {
 const marked = args.includes('--supersedes') ? { supersedes: arg('supersedes') } : {};
 // A late report lands after the starter's read, just before the close that rests on it.
 if (args.includes('--if-newest') && existsSync(root + '/late.json')) {
  appendFileSync(root + '/reports.jsonl', readFileSync(root + '/late.json', 'utf8'));
  rmSync(root + '/late.json');
 }
 // As the Business, a report bound to the one its sender read is kept only while that one is still the session's newest.
 if (args.includes('--if-newest') && Number(arg('if-newest')) !== lines('/reports.jsonl').findLastIndex(row => row.session === arg('session')) + 1) {
  process.stdout.write(JSON.stringify({ code: 'session_changed' }));
  process.exit(1);
 }
 appendFileSync(root + '/reports.jsonl', JSON.stringify({ session: arg('session'), state: arg('state'), by, ...marked }) + '\\n');
 // As the Business, the reply echoes a kept supersedes and gives a start its own id; one that predates the id gives none.
 const report = arg('state') === 'started' && !existsSync(root + '/no-receipt') ? { report: String(lines('/reports.jsonl').length) } : {};
 out = { session: arg('session'), state: arg('state'), ...marked, ...report };
} else if (tool === 'installations.list') out = { apps: [] };
process.stdout.write(JSON.stringify(out));
`;
// during-poll: report finished when told (agent-go), answered, then exit. late: the report is sent and unanswered (the
// client gave up) and lands as the starter closes the setup. lost: exit with no final report. limited: report working, then the plan's
// limit ends it for a day. idle: wait to be stopped.
const agentSource = (root, node) => `#!/bin/bash
brief=$(cat)
session=$(printf '%s' "$brief" | grep -o 'session setup-[0-9a-f-]*' | head -1 | cut -d' ' -f2)
root=${JSON.stringify(root)}
echo "$session" >> "$root/agent-sessions"
case "$(cat "$root/agent-mode")" in
 during-poll) : > "$root/agent-running"; while [ ! -e "$root/agent-go" ]; do sleep 0.02; done
  FAKE_BY=agent ${JSON.stringify(node)} "$root/rer.mjs" business call session.report --session "$session" --state finished --words 'Set up.' --json > /dev/null ;;
 late) printf '{"session":"%s","state":"finished","by":"agent, late"}\\n' "$session" > "$root/late.json" ;;
 lost) ;;
 limited) FAKE_BY=agent ${JSON.stringify(node)} "$root/rer.mjs" business call session.report --session "$session" --state working --words 'Preparing.' --json > /dev/null
  printf '%s\\n' '{"type":"item.completed","item":{"type":"agent_message","text":"Preparing."}}' "{\\"type\\":\\"turn.failed\\",\\"error\\":{\\"code\\":\\"usage_limit_reached\\",\\"resets_at\\":$(($(date +%s) + 86400))}}"
  : > "$root/agent-exited"; exit 1 ;;
 idle) exec sleep 30 ;;
esac
: > "$root/agent-exited"
`;

export async function setupRace({ mode, requests = [], receipt = true }) {
 const root = await mkdtemp(join(process.env.TMPDIR ?? tmpdir(), 'setup-race-'));
 const file = name => join(root, name);
 const folder = file('company');
 await mkdir(join(folder, 'passes'), { recursive: true, mode: 0o700 });
 await mkdir(file('bin'));
 await writeFile(file('rer.mjs'), rerSource(root));
 await writeFile(file('bin/codex'), agentSource(root, process.execPath));
 await chmod(file('bin/codex'), 0o700);
 await writeFile(file('agent-mode'), mode);
 if (!receipt) await writeFile(file('no-receipt'), '');
 await writeFile(file('requests.json'), JSON.stringify(requests));
 // A manager session's workload: record what woke it and end at once.
 await writeFile(join(folder, 'pass.env'), `printf '%s\\n' "$starter_wake" >> ${JSON.stringify(file('passes.log'))}\nexit 0\n`);
 const settings = file('starter.json');
 await writeFile(settings, JSON.stringify({ folder, harness, node: process.execPath, rer: file('rer.mjs'), origin: 'https://business.example',
  agent: { kind: 'codex', bin: file('bin/codex') }, env: { HOME: root, TMPDIR: root, PATH: '/usr/bin:/bin' } }), { mode: 0o600 });
 const exists = name => stat(file(name)).then(() => true, () => false);
 const text = name => readFile(file(name), 'utf8').catch(() => '');
 const lines = async name => (await text(name)).split('\n').filter(Boolean);
 const until = async (check, what) => {
  for (let i = 0; i < 400; i++) { if (await check()) return; await delay(25); }
  throw Error('timed out waiting for ' + what);
 };
 const polls = async () => (await lines('calls.jsonl')).filter(line => JSON.parse(line).tool === 'read_handover').length;
 let starter, exited;
 const race = {
  root,
  start() {
   starter = spawn(process.execPath, ['--import', new URL('./short-poll.mjs', import.meta.url).href, join(harness, 'starter', 'main.mjs'), settings],
    { env: { HOME: root, TMPDIR: root, PATH: '/usr/bin:/bin' }, stdio: 'ignore' });
   exited = once(starter, 'close');
  },
  async stop() { if (starter?.exitCode === null) { starter.kill('SIGTERM'); await exited; } },
  // The starter alone is lost (SIGKILL); the setup group it began lives on.
  async crash() { if (starter?.exitCode === null) { starter.kill('SIGKILL'); await exited; } },
  until, exists,
  // The setup agent and its whole process group are gone: the lock it held is released only after that.
  agentGone: () => until(async () => await exists('agent-exited') && !await exists('company/passes/.lock'), 'the setup group to end'),
  async hold() { await writeFile(file('hold'), ''); await until(() => exists('held'), 'a held Business read'); await rm(file('held')); },
  release: () => writeFile(file('release'), ''),
  agentGo: () => writeFile(file('agent-go'), ''),
  setMode: next => writeFile(file('agent-mode'), next),
  async settle(n = 6) { const from = await polls(); await until(async () => await polls() >= from + n, n + ' more starter polls'); },
  reports: async () => (await lines('reports.jsonl')).map(line => JSON.parse(line)).filter(row => row.session.startsWith('setup-')),
  setups: () => lines('agent-sessions'),
  passes: () => lines('passes.log'),
  snapshot: async () => JSON.parse(await text('starter-wakes.json') || 'null'),
  async close() { await race.stop(); await rm(root, { recursive: true, force: true }); },
 };
 return race;
}

// The newest state of each setup session, as the starter reads it, and who wrote each report.
export const summary = async race => {
 const reports = await race.reports(), newest = {};
 for (const row of reports) newest[row.session] = row.state;
 return { reports: reports.map(row => `${row.state} by ${row.by}`), newest: Object.values(newest), setups: (await race.setups()).length,
  snapshot: (await race.snapshot()) ? 'saved' : 'none', passes: await race.passes() };
};
