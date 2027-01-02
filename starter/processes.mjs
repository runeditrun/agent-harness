import { execFile, spawn } from 'node:child_process';
import { constants, lstat, mkdir, open, readlink, rmdir, symlink, unlink } from 'node:fs/promises';
import { dirname, join, relative } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { promisify } from 'node:util';
import { ownKeysFolder } from './own-key.mjs';
import { urgentReason } from './urgent.mjs';
import { catalogueRelease, cutReason } from './wakes.mjs';

const exec = promisify(execFile);
// Under launchd's 20 s exit timeout, so Stop or Disconnect ends the whole session before the service is killed.
const graceMs = 15_000;
export const primaryAgent = config => Array.isArray(config.agent) ? config.agent[0] : config.agent;
const skill = config => join(config.harness, 'skills', 'manage-on-schedule');
// A sealed start (seal.py) gives the starter these variables; every child gets them over its settings' env.
const sealKeys = ['HOME', 'PATH', 'TMPDIR', 'TMPPREFIX', 'CLAUDE_CODE_TMPDIR', 'MAC_CHROMIUM_TMPDIR', 'XDG_CONFIG_HOME', 'NPM_CONFIG_USERCONFIG', 'GIT_CONFIG_NOSYSTEM',
 'GIT_CONFIG_GLOBAL', 'GIT_TERMINAL_PROMPT', 'GIT_SSH_COMMAND', 'AWS_CONFIG_FILE', 'AWS_SHARED_CREDENTIALS_FILE', 'AZURE_CONFIG_DIR', 'ANTHROPIC_MODEL',
 'STARTER_SEALED'];
const sealed = process.env.STARTER_SEALED === '1' ? Object.fromEntries(sealKeys.map(key => [key, process.env[key]]).filter(([, value]) => value !== undefined)) : {};
export const childEnv = config => ({ ...config.env, ...sealed });

export async function call(config, tool, args = [], signal) {
 try {
  const { stdout } = await exec(config.node, [config.rer, 'business', 'call', tool, ...args, '--json'], {
   cwd: config.folder, env: childEnv(config), signal, timeout: 30_000, maxBuffer: 2_000_000,
  });
  return JSON.parse(stdout);
 } catch (error) {
  const ended = /pairing was revoked or expired|computer is not paired|computer was revoked on the server|credential is missing/i.test(error.stderr ?? '');
  // Only the Business refusal code is kept (never its message), so a watch can say why it waits: the JSON code, or the
  // code in parentheses that rer prints for a refused call.
  const output = `${error.stdout ?? ''}\n${error.stderr ?? ''}`;
  // A tool the owner has not added yet has a code of its own here: only the owner can change that, not a session.
  const code = /"reason"\s*:\s*"tool-not-chosen"/.test(output) ? 'tool_not_chosen' : /"code"\s*:\s*"([a-z][a-z0-9_]{0,63})"/.exec(output)?.[1] ?? /\(([a-z]+(?:_[a-z]+)+)\)/.exec(error.stderr ?? '')?.[1];
  // A Business refusal says which reading it is (service broken, no such system, access denied); a call that timed out or
  // answered nothing readable says none.
  const reading = /"reading"\s*:\s*"(service broken|no such system|access denied)"/.exec(output)?.[1];
  // How the call ended, for the starter's log: rer's exit status, a timeout, or an answer that was not JSON.
  const exit = error.killed ? 'timed out' : Number.isInteger(error.code) ? `exit ${error.code}` : error.code ?? 'answer not JSON';
  throw Object.assign(Error(`Business could not answer ${tool}.`), { ended, code, reading, tool, exit });
 }
}

// The pass runner and release watcher read the harness as pack/ in the company folder.
export async function linkPack(config) {
 const pack = join(config.folder, 'pack');
 try { await lstat(pack); } catch (error) {
  if (error.code !== 'ENOENT') throw error;
  await symlink(relative(config.folder, config.harness), pack);
 }
}

// The same lock run-pass.sh takes: setup and a pass never run at once.
export async function takeLock(config) {
 const lock = join(config.folder, 'passes', '.lock');
 await mkdir(dirname(lock), { recursive: true, mode: 0o700 });
 try { await mkdir(lock); } catch (error) { if (error.code === 'EEXIST') return null; throw error; }
 return () => rmdir(lock).catch(() => {});
}

// Setup holds the same passes/.lock, as a link to the empty passes/.lock-setup: run-pass.sh, rer_update.py and an older
// starter take any entry there as held, and a link is made in one step, so no loss leaves it half made. Its holder keeps
// an exclusive flock on passes/.lock-owner, and the setup group's leader inherits that open file (fd 3): the kernel lets
// it go only when the starter and the leader have both ended, never by a number or a time. A link with no flock is a
// setup that ended without its starter. The owner file names the setup's process group, so a leader killed alone is not
// taken for its agent's end. Once setup is done the link is let go (releaseEndedSetup); before that a contender for setup
// takes it over, flock first and only once that group has no member, and starts a new attempt that names the earlier one in
// supersedes (main.mjs), so the Business keeps at most one finish whatever lands late.
const setupLink = '.lock-setup';
async function holdOwner(config) {
 const owner = await open(join(config.folder, 'passes', '.lock-owner'), constants.O_RDWR | constants.O_CREAT | constants.O_NOFOLLOW, 0o600);
 // A flock belongs to the open file, not to a process: the helper takes it on this descriptor and it stays with it.
 const taken = await new Promise(resolve => {
  const helper = spawn('python3', ['-I', '-c', 'import fcntl; fcntl.flock(3, fcntl.LOCK_EX | fcntl.LOCK_NB)'],
   { cwd: config.folder, env: childEnv(config), stdio: ['ignore', 'ignore', 'ignore', owner.fd] });
  helper.once('error', () => resolve(false));
  helper.once('close', code => resolve(code === 0));
 });
 if (taken) return owner;
 await owner.close();
 return null;
}
const isSetupLink = lock => readlink(lock).then(target => target === setupLink, () => false);
// A group the kernel still has, or one this process may not signal (another seal's), counts as alive.
export const groupAlive = pgid => { try { return process.kill(-pgid, 0); } catch (error) { return error.code !== 'ESRCH'; } };
async function namedGroup(owner) {
 const { bytesRead, buffer } = await owner.read(Buffer.alloc(32), 0, 32, 0);
 return Number(buffer.toString('utf8', 0, bytesRead).trim());
}

// null while another holds the pass lock; a setup link whose holders have all ended is taken over.
export async function takeSetupLock(config) {
 const passes = join(config.folder, 'passes'), lock = join(passes, '.lock');
 await mkdir(join(passes, setupLink), { recursive: true, mode: 0o700 });
 const owner = await holdOwner(config);
 if (!owner) return null;
 try { await symlink(setupLink, lock); } catch (error) {
  if (error.code === 'EEXIST' && await isSetupLink(lock)) {
   const pgid = await namedGroup(owner);
   if (!(pgid > 1 && groupAlive(pgid))) return held(lock, owner, true);
  }
  await owner.close();
  if (error.code === 'EEXIST') return null;
  throw error;
 }
 return held(lock, owner);
}
async function held(lock, owner, takenOver = false) {
 await owner.truncate(0);
 let released;
 return {
  fd: owner.fd, takenOver,
  name: pgid => owner.write(String(pgid), 0).catch(() => {}),
  unlock: () => released ??= (async () => {
   if (await isSetupLink(lock)) await unlink(lock).catch(() => {});
   await owner.close();
  })(),
 };
}

// Setup is done (a finished setup in the Business, or the saved snapshot): a setup lock whose holders have all ended is
// let go, so the first manager session and every later one can take the pass lock. True when it was.
export async function releaseEndedSetup(config) {
 const lock = join(config.folder, 'passes', '.lock');
 if (!await isSetupLink(lock)) return false;
 const owner = await holdOwner(config);
 if (!owner) return false;
 try {
  if (!await isSetupLink(lock)) return false;
  await unlink(lock);
  return true;
 } finally { await owner.close(); }
}

// Runs one process group with the agent's sign-in environment. completed resolves to its exit code (-1 on a signal or spawn error).
// A prompt goes in on stdin, never in argv: every process of this user can read another's arguments.
function startGroup(config, bin, args, { stdio = 'ignore', input, extraEnv = {}, fds = [] } = {}) {
 const primary = primaryAgent(config);
 // Every child gets the paired node and rer: the watcher verifies a signed release notice with them, and so can a pass that checks a release itself.
 const env = { ...childEnv(config), RER_STARTER_SETTINGS: config.settingsFile, RER_STARTER_NODE: config.node, RER_STARTER_RER: config.rer, RER_OWN_KEYS: ownKeysFolder(config), ...extraEnv, ...(config.desktop ? { RER_DESKTOP_AGENT: '1' } : {}) };
 // The desktop installer puts the company's selected launcher first on PATH.
 if (config.desktop !== true && !sealed.PATH && primary.bin) env.PATH = `${dirname(primary.bin)}:${env.PATH}`;
 const child = spawn(bin, args, { cwd: config.folder, env, stdio: input === undefined ? stdio : ['pipe', 'ignore', 'ignore', ...fds], detached: true });
 if (input !== undefined) {
  child.stdin.on('error', () => {});
  child.stdin.end(input);
 }
 let stopping;
 // A member left in the group when the leader closes (a session's background worker) would run on past Stop and beside the
 // next session: the group ends before completed resolves, so the lock, the next session and Stop wait for it.
 const completed = new Promise(resolve => {
  child.once('error', () => resolve(-1));
  child.once('close', code => resolve(code ?? -1));
 }).then(async code => {
  if (child.pid) stopping ??= stopGroup();
  await stopping;
  return code;
 });
 // true once delivered, false when the group is gone (ESRCH), null when refused (EPERM). macOS refuses a group whose members
 // have all exited but are not reaped yet (this leader, or a child launchd has still to reap), and equally a live group this
 // process may not signal (a sandbox rule), so a refusal alone proves neither.
 const kill = signal => {
  // No pid is reused while a group of that number has a member: once the leader is reaped, a process holding its pid means
  // this group ended, and the number now names another.
  if (child.exitCode !== null || child.signalCode !== null) {
   try { process.kill(child.pid, 0); return false; } catch (error) { if (error.code !== 'ESRCH') return false; }
  }
  try { return process.kill(-child.pid, signal); }
  catch (error) { if (error.code === 'ESRCH') return false; if (error.code === 'EPERM') return null; throw error; }
 };
 // The runner can exit on TERM before a managed child does. Give the entire group the grace period: only ESRCH ends it
 // early, and an exited member's reap turns a refusal into ESRCH within it.
 const stopGroup = async () => {
  if (kill('SIGTERM') === false) return;
  const deadline = performance.now() + graceMs;
  while (performance.now() < deadline) {
   await delay(100);
   if (kill(0) === false) return;
  }
  if (kill('SIGKILL') === null) {
   console.error(`${new Date().toISOString()} The Business starter (${process.pid}) could not stop process group ${child.pid}: its signals were refused for ${graceMs / 1000} s.`);
  }
 };
 return {
  completed, pid: child.pid,
  stop() {
   if (child.pid) stopping ??= stopGroup();
  },
 };
}

// The group's leader (agent_pool.py) keeps the setup lock's owner file as fd 3 until it ends; its agent does not inherit it.
export function startSetup(config, session, reasons, lock, earlier = '') {
 const brief = `You are this company's general manager, setting it up, working from the current company folder. Read the pinned harness at ${JSON.stringify(config.harness)}:
AGENTS.md, company/README.md and skills/set-up/SKILL.md. This computer is paired under the owner’s Connect consent.
Start with rer business call read_handover --json, using the installed rer on PATH. For a question these leave open, the Business guide is at ${config.origin}/agents/business.md.
Reason for this session: ${JSON.stringify(reasons)}.
Set up every chosen tool, with helpers as you see fit, and move the work from the old tools. See each tool's first real company work saved and read back through the paired tool.
The starter reported session ${session} started. Use that name for session.report updates and end it with finished or stopped.
An earlier setup attempt${earlier ? `, ${earlier}, which this session replaces,` : ''} may already have done some of these steps: before each step, look at what is already there and report what you found.`;
 const args = ['-I', join(config.harness, 'starter', 'agent_pool.py'), config.settingsFile,
  join(config.folder, 'passes', session), '--setup'];
 const work = startGroup(config, 'python3', args, { input: brief, fds: [lock.fd], extraEnv: { RER_SESSION: session } });
 if (work.pid) lock.name(work.pid);
 return { ...work, completed: work.completed.finally(lock.unlock) };
}

// One manager session under the scheduled authority, its command guard and the pass lock (exit 75 while another session
// holds it). What woke it goes to run-pass.sh on stdin, with each further queued wake (also) named the same way, and after an
// empty line what is open at the Business (open-now.mjs).
const queuedWake = event => event.reason === 'urgent' ? urgentReason(event)
 : `Business handover wake: ${JSON.stringify(event)}${event.reason === 'owner_answer' ? '' : '. Read the current handover for this item'}`;
// Release wakes come only with immediate release intake (README).
const immediateRelease = "This company is set to take every tool release as it publishes: a wake for a release is that work, and its cost is no sign the company is overspending";
export function runPass(config, reasons, event, also = [], open = '') {
 // A request is named by its id: the owner's words are with what is open, or in the Business.
 const item = event?.reason === 'owner_request'
  ? `The owner asked the company's agents for something: request ${event.id}, asked at ${event.at}. Do it, and answer them with request.reply`
  : event?.reason === 'release_answer'
  ? `A publisher answered held release ${event.releases.join(', ')} with a release-answer line in the record's manager-jobs.md. Read the answer and decide the hold now`
  : event?.reason === 'rer_updated'
  ? `The company's rer was updated. Check \`rer --version\` if work was waiting on it`
  : event && queuedWake(event);
 const release = reasons.includes(catalogueRelease) || ['release_answer', 'rer_updated'].includes(event?.reason);
 const intake = release && config.releaseIntake === 'immediate' ? [immediateRelease] : [];
 const input = [...reasons, ...(item ? [item] : []), ...intake, ...also.map(queuedWake)];
 return startGroup(config, '/bin/bash', [join(skill(config), 'run-pass.sh'), config.folder, primaryAgent(config).kind, '--user', '--wake'], {
  input: input.join('; ') + (open && `\n\n${open}`),
 });
}

// The manager's session for customers' messages alone: the calls that read them, one a line, and what is open (messages.mjs).
export function runMessages(config, calls, open) {
 return startGroup(config, '/bin/bash', [join(skill(config), 'run-pass.sh'), config.folder, primaryAgent(config).kind, '--user', '--messages'], {
  input: calls + (open && `\n\n${open}`),
 });
}

// A manager session for tool events, or to go on with one that was cut (no events), beside any other session under its own lock.
export function runBeside(config, events) {
 const payload = events.map(({ seat, tool, kind, id, subject, at }) => ({ seat, tool, kind, id, subject, at }));
 return startGroup(config, '/bin/bash', [join(skill(config), 'run-pass.sh'), config.folder, primaryAgent(config).kind, '--user', '--beside'], {
  input: payload.length ? 'Tool events: ' + JSON.stringify(payload) : cutReason,
 });
}

// An unsealed starter applies the request itself; a sealed one restarts, and seal.py does (rer_update.py).
export function updateRer(config, ...args) {
 return startGroup(config, 'python3', ['-I', '-B', join(config.harness, 'starter', 'rer_update.py'), config.settingsFile, ...args], { stdio: ['ignore', 'inherit', 'inherit'] });
}

// No model and no credentials: public tags, the publisher's signed notice (checked by the company's own rer) and the runs it
// names as its proof; only a green release starts a locked pass.
export function watchReleases(config, deferPasses = false) {
 const args = ['-I', join(skill(config), 'release-watch.py'), config.folder, primaryAgent(config).kind];
 if (deferPasses) args.push('--defer-passes');
 return startGroup(config, 'python3', args, { stdio: ['ignore', 'inherit', 'ignore'] });
}
