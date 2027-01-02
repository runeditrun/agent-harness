import { execFile } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { existsSync } from 'node:fs';
import { lstat, readFile, rename, rm, stat, writeFile } from 'node:fs/promises';
import { basename, dirname, join, resolve } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { promisify } from 'node:util';
import { call, groupAlive, linkPack, releaseEndedSetup, runBeside, runMessages, runPass, startSetup, takeLock, takeSetupLock, updateRer, watchReleases } from './processes.mjs';
import { acknowledgedAlerts, alertNotes, doorLook, doorOf, healthLook, isDoor, noteAlerts, secondLookMs, standing, toldBefore } from './alerts.mjs';
import { watchTools } from './health.mjs';
import { keepSealTemp } from './seal-temp.mjs';
import { acknowledge, harnessWatch, installReason, newInstall, readInstalls } from './install.mjs';
import { cutReason, nextWork, queueReleaseAnswers, queueRequests, queueRerVersion, queueWaited, queueWakes } from './wakes.mjs';
import { askAgain, findOffers } from './outside.mjs';
import { answeredMeanwhile, handoverSeen, observeAnswers, openNow } from './open-now.mjs';
import { askSignIn } from './sign-in.mjs';
import { noteOwnKeys, ownKeyReports, ownKeysNow, withOwnKeys } from './own-key.mjs';
import { lookKeys, lookReasons, looksAfter, looksOf, makeLooks } from './looks.mjs';
import { ownerState } from './pause.mjs';
import { messageCalls, onlyMessages } from './messages.mjs';
import { peopleDue, peopleReason, peopleTaken, peopleWaiting, queuePeople } from './people.mjs';
import { forget, noteSession, noteTold, stuckReport } from './stuck.mjs';
import { customerFeed, nextLook, pollToolEvents, queueToolEvents, toolPollMs, toolSources } from './tool-events.mjs';
import { installedVersions, queueUrgent, readUrgent } from './urgent.mjs';

const pollMs = 30_000, healthMs = 5 * 60_000, releaseMs = 10 * 60_000, retryMs = 5 * 60_000, urgentMs = 15 * 60_000;
const terminal = new Set(['finished', 'stopped', 'waiting']);
const busy = 75, exhausted = 76, restart = 77, launcherDeferred = 78, signedOut = 79, cutShort = 80;
// A setup that ended with exit 0, and was refused because Codex here is set to only read files (codex_access.py). Only its closing words differ.
const readOnly = 81;
// How a session ends that did not fail: it was refused before it began, or its last connection's limit cut it short
// (agent_pool.py). What it waits for is told on its own.
const deferred = new Set([busy, exhausted, launcherDeferred, signedOut, cutShort]);
const handoverWakes = new Set(['owner_answer', 'new_work']);
// A wait longer than an unknown reset's quarter hour (agent_limits.py) is one the owner is told about.
const tellLimitMs = 20 * 60_000;
// The session the starter tells the owner in that no agent with room is signed in; the Business keeps it, so a restart finds it.
const signInSession = 'agent-signed-out-';
// A signed-out agent is refused within seconds; a session still running after this is at work.
const refusedMs = 2 * 60_000;
// While the owner is asked to sign in, how often each connection is asked whether somebody has: this long times their number.
const signInMs = 60_000;
// Every ask for a tool that is not paired yet is a failed line in the owner's Activity, so each refusal doubles the wait for
// the next ask, up to this. A session is what pairs a tool: one that ended well starts the asking over. A tool the owner has not added yet
// is asked for this seldom from the start, and at once when the owner's choice changes; it wakes nobody.
const unpairedMs = 2 * 3600_000;
// Bound fresh choices on the starter's clock so a typo neither spins sessions nor silences the company.
const nextMinMs = 15 * 60_000, nextDefaultMs = 24 * 3600_000, nextMaxMs = 7 * 24 * 3600_000;
const recordOf = folder => join(folder, existsSync(join(folder, 'record')) ? 'record' : 'operations');
// Under it, `answered 12 15` names the owner's answers it dealt with that came while it ran, a held call's by its approval id
// (open-now.mjs), `waiting <approval id>` a held call it goes on after (queueWaited), and each `look {…}` line a read that the starter
// makes for it until the answer changes (looks.mjs).
async function nextSession(folder) {
 const path = join(recordOf(folder), 'next-session');
 try {
  const info = await stat(path);
  if (info.isFile() && info.size < 4096) {
   const [words, ...lines] = (await readFile(path, 'utf8')).trim().split('\n').map(line => line.trim());
   const named = word => [words, ...lines].filter(line => new RegExp(`^${word}\\b`).test(line)).flatMap(line => line.slice(word.length).match(/[\w-]+/g) ?? []);
   return { words, lines, writtenAt: info.mtimeMs, answered: named('answered'), waiting: named('waiting') };
  }
 } catch {}
 return { words: '', lines: [], writtenAt: 0, answered: [], waiting: [] };
}

function appointment(words) {
 if (/^(?:answered|waiting|look)\b/i.test(words)) return NaN;
 // Date.parse rolls a nonexistent February 29 into March. Check the date as written, before a zone offset
 // can move it across midnight. A four-digit year keeps a short year like 29 distinct from a day.
 const [date] = words.split(/[T\s]\d\d?:/i, 1), day = date.match(/\b(?:29|30|31)\b/);
 if (day && /\b\d{4}\b/.test(date) && new Date(date + ' UTC').getUTCDate() < Number(day[0])) return NaN;
 return Date.parse(words);
}

// A session called early hasn't handled the scheduled wake, even if it came due while the session ran.
// Only a new, in-range choice by the full manager can defer it. A short session can bring it forward.
async function chosenNext(folder, startedAt, kept, now = Date.now()) {
 const { words } = await nextSession(folder);
 const at = kept ? appointment(words) : Date.parse(words), earliest = now + nextMinMs;
 let latest = now + nextMaxMs;
 if (kept) {
  if (!(at > startedAt) || at > latest || at === appointment(kept.words)) return kept.at;
  if (kept.messages || at < earliest) latest = Date.parse(kept.at);
 }
 const choice = at > startedAt ? at : startedAt + nextDefaultMs;
 return new Date(Math.min(Math.max(choice, earliest), latest)).toISOString();
}

// Each connection with the time its limit ends, 0 for one with room.
async function connectionsReadyAt(config) {
 const limits = await read(join(config.folder, 'passes', '.agent-limits.json')) ?? {};
 return [config.agent].flat().map(agent => {
  const { kind, home } = agent, account = home ?? config.env[kind === 'claude' ? 'CLAUDE_CONFIG_DIR' : 'CODEX_HOME'] ?? '';
  return { agent, at: (limits[kind + ':' + account] ?? 0) * 1000 };
 });
}
// When the first connection has room. Every one takes every session, Claude first (agent_pool.py, routes.py), so room on any is enough.
const poolReadyAt = async config => Math.min(...(await connectionsReadyAt(config)).map(({ at }) => at));

// What that seat's last session left when its plan's limit or an ended sign-in cut it in the middle (agent_pool.py). The file goes with
// the first session that ends well, so until then it is work of its own: what woke the cut session may be over by now.
const leftCut = (config, seat) => existsSync(join(config.folder, 'passes', `.cut-${seat}.json`));

async function save(path, value) {
 const staged = path + '.' + randomUUID();
 try {
  await writeFile(staged, JSON.stringify(value) + '\n', { flag: 'wx', mode: 0o600 });
  await rename(staged, path);
 } finally { await rm(staged, { force: true }); }
}
async function readText(path) {
 try { return await readFile(path, 'utf8'); }
 catch (error) { if (error.code === 'ENOENT') return null; throw error; }
}
async function read(path) {
 const text = await readText(path);
 if (text === null) return null;
 try { return JSON.parse(text); } catch { throw Object.assign(Error('A starter file is not JSON.'), { path, code: 'not JSON' }); }
}
// Why a check failed, with no secret: the Business call and its refusal code or exit, the file and its error code, or the
// error's kind and the starter line it came from. Never an error's message, which can carry a reply or a path's contents.
function failure(error) {
 if (!(error instanceof Object)) return typeof error;
 if (error.tool) return `Business call ${error.tool}: ${error.code ?? error.exit}`;
 if (error.path) return `${basename(error.path)}: ${error.code ?? error.name}`;
 const at = /\/([\w.-]+\.mjs):(\d+)/.exec(error.stack ?? '');
 return `${typeof error.code === 'string' ? error.code : error.name ?? 'unknown'}${at ? ` at ${at[1]}:${at[2]}` : ''}`;
}

// The starter reports into a setup session before its agent starts (started), and once the plan's limit cut that agent short
// (waiting, so Setup does not go on saying it is being set up). That waiting names the report it read (--if-newest), so the
// Business keeps it only if the agent's own final report did not land meanwhile. Any other agent-limit waiting has its own session.
// A setup that ended before any report of its own is closed as stopped, bound to the starter's own start (noteSilentSetup).
async function run(file) {
 const info = await lstat(file);
 if (!info.isFile() || info.uid !== process.getuid() || (info.mode & 0o077)) throw Error('Starter settings must be a private file owned by this user.');
 const config = await read(file), snapshot = join(dirname(file), 'starter-wakes.json');
 config.settingsFile = resolve(file);
 const versionOf = async rer => (await read(join(dirname(rer), '..', 'package.json')).catch(() => null))?.version;
 // Connect brings a desktop's harness and the rer that runs its service together, so that rer's version names both.
 const packVersion = config.desktop === true ? await versionOf(config.rer) : undefined;
 // Keep the desktop service settings pinned while scheduled calls and the PATH launcher both follow the current package.
 if (config.desktop === true) {
  const { stdout } = await promisify(execFile)('python3',
   ['-I', '-B', join(config.harness, 'starter', 'rer_update.py'), config.settingsFile, '--desktop-launcher'],
   { cwd: config.folder, env: config.env, timeout: 10_000 });
  config.rer = stdout.trim();
 }
 // A joined computer can instead supply its own launcher, which the company installer cannot replace.
 const companyLauncher = config.rer === join(config.folder, 'sandbox/rer/node_modules/@runeditrun/rer/global/rer.mjs');
 const immediateReleases = config.releaseIntake === 'immediate';
 const eventFile = join(dirname(file), 'starter-events.json');
 // The watch receipt: this process's own count of fulfilled polls per watch, so a timed preflight can attribute one to it.
 const watchFile = join(dirname(file), 'starter-watch.json');
 // The installed harness identities completed passes ran on (install.mjs), apart from the snapshot an older starter rewrites.
 const installFile = join(dirname(file), 'starter-install.json'), harnessIdentity = harnessWatch(config.harness);
 let installs = await readInstalls(installFile);
 const receipt = { pid: process.pid, started_at: new Date().toISOString(), watches: {} };
 const available = new Map(), access = new Map();
 let apps, nextApps = 0;
 const nextToolPoll = new Map(), unpaired = new Map(), offers = new Map();
 await linkPack(config);
 let previous = await read(snapshot), events = await read(eventFile) ?? { seen: {}, pending: [] };
 if (previous && !previous.alerts) {
  previous = { ...previous, alerts: toldBefore(previous) };
  events = { ...events, alerts: [...events.alerts ?? [], ...previous.alerts] };
  await save(eventFile, events);
 }
 // Only immediate release intake retries a closed door after a restart: a daily install must not wake a manager for an unchanged door.
 if (immediateReleases && previous) previous = { ...previous, alerts: previous.alerts.filter(row => row.until || !isDoor(row)) };
 // worker holds passes/.lock (setup, manager session, release); beside is a manager session for tool events under its own
 // lock, so a tool's event starts while another session runs instead of queuing behind it.
 // lastRead is the last handover read whole: a save on the way out judges the owner's answers by it.
 let worker, beside, lastRead, nextHealth = 0, nextRelease = 0, retryAt = 0, pollDelay = pollMs, toldLimit = 0;
 let launcherRetryAt = 0, lookAt = 0, nextUrgent = 0, urgent = null, chosen;
 // When customers are looked at next, how long the last failed look waits, and what the Business last said the help desk reported.
 let customersAt = 0, customersWait = 0, reported, nextLooks = 0;
 // The agents' last answer while the owner is asked to sign in, and whether it said a sign-in works with no session since to bear it out.
 let signIn, askSignInAt = 0, vouched = false;
 let resting = false;
 const stop = new AbortController();
 const finish = () => stop.abort();
 process.on('SIGINT', finish);
 process.on('SIGTERM', finish);
 const business = (tool, args, signal = stop.signal) => call(config, tool, args, signal);
 // Every look at a tool goes by the owner's own key where they keep one here, and by the Business's access where not.
 const looks = withOwnKeys(config, business, seed => apps?.find(({ app }) => app === seed)?.installation_id);
 let ownKeys = await ownKeysNow(config);
 const report = (session, state, words, ...more) => business('session.report', ['--session', session, '--state', state, '--words', words, ...more]);
 // Every setup start is marked, so the Business keeps one attempt: it names the newest unfinished setup session of a fresh handover
 // or, with none, is the first start (''). There is no unguarded fallback and no resend. Any refusal or
 // unknown outcome throws, so no agent runs under that name; the next turn starts a new name from a new handover.
 const startSetupSession = (session, earlier) => report(session, 'started', 'Your background agent is starting setup.', '--supersedes', earlier);
 // The owner is told once that no agent with room is signed in. It ends when a session works, or before one when an agent's provider
 // answers for its sign-in (sign-in.mjs); what waited then starts at once. A session refused after such an answer shows that
 // the answer proves nothing here, so the next telling waits for a session that works.
 const signInTold = handover => handover.sessions?.find(row => row.session.startsWith(signInSession) && row.state === 'waiting');
 const agents = [config.agent].flat(), agentName = agents[0].kind === 'claude' ? 'Claude Code' : 'Codex';
 const signedOutWords = agents.length > 1
  ? 'Every AI account this company may use now is signed out on this computer, so no work can start. Sign in to one of them there again. Work starts again by itself.'
  : `${agentName} is signed out on this computer, so no work can start. Open it there and sign in. Work starts again by itself.`;
 const signedInWords = agents.length > 1 ? 'An AI account can be used again on this computer. Work goes on.' : `${agentName} is signed in again. Work goes on.`;
 const works = active => active && active.kind !== 'release' && (active.done ? active.code === 0 : Date.now() - active.startedAt > refusedMs);
 // Answers whether nobody is signed in, so no session need start only to be refused.
 const noteSignIn = async (handover, sessions) => {
  const told = signInTold(handover), worked = sessions.some(works);
  const refused = sessions.some(active => active?.done && active.code === signedOut);
  if (worked) vouched = false;
  if (!told) {
   signIn = undefined;
   if (!refused || worked) return false;
   await report(signInSession + Math.round(Date.now() / 1000), 'waiting', signedOutWords);
   console.log(`${new Date().toISOString()} No agent connection with room is signed in.`);
   return false;
  }
  if (!worked && !refused && Date.now() >= askSignInAt) {
   const room = (await connectionsReadyAt(config)).filter(({ at }) => at <= Date.now()).map(({ agent }) => agent);
   askSignInAt = Date.now() + signInMs * Math.max(1, room.length);
   signIn = await askSignIn(config, room, Number(told.session.slice(signInSession.length)) * 1000);
   if (stop.signal.aborted) return true;
  }
  const answered = signIn === 'works' && !vouched;
  if (!worked && !answered) return signIn === 'no';
  await report(told.session, 'finished', signedInWords);
  console.log(`${new Date().toISOString()} An agent connection is signed in again (${worked ? 'a session works' : 'its provider answers for the sign-in'}).`);
  if (answered && !worked) { vouched = true; retryAt = 0; }
  signIn = undefined;
  return false;
 };
 const saveProgress = async next => { await save(snapshot, next); previous = next; };
 const saveEvents = async next => { await save(eventFile, next); events = next; };
 // A session acknowledges its own wake and every handover wake it was also named (one session reads one current handover). A
 // finished setup covers the handover wakes the Business stamped before it started: the connection it was started for.
 const finishPass = async ({ kind, next, event, also = [], toolEvents, people = [], alone, looked, kept, startedAt, installed, seen }, { paused = false, handover } = {}) => {
  if (next) {
   // A finished setup leaves the first session to read what each tool saved; a manager session sets its next time.
   const progress = kind === 'setup' ? { ...next, firstManagementPending: true }
    : kind === 'pass' ? { ...next, nextWakeAt: await chosenNext(config.folder, startedAt, kept) } : next;
   await saveProgress(paused ? { ...progress, paused: true } : progress);
  }
  const handled = new Set(toolEvents ?? [event, ...also].filter(Boolean));
  // An answer that came while this session ran, and that it dealt with, starts no other.
  const answers = kind === 'pass' && handover ? events.pending.filter(row => row.reason === 'owner_answer' && !handled.has(row)) : [];
  const said = answers.length ? await nextSession(config.folder) : undefined;
  if (said?.writtenAt > startedAt) {
   const dealt = answeredMeanwhile(answers, seen, handover,
    // A line an earlier session left says nothing about this one.
    { ...said, answered: said.answered.filter(id => !seen.named.includes(id)) });
   if (dealt.length) console.log(`${new Date().toISOString()} The owner's answer that came during a session was dealt with in it.`);
   for (const row of dealt) handled.add(row);
  }
  const covered = row => kind === 'setup' && handoverWakes.has(row.reason) && Date.parse(row.at) <= startedAt;
  const pending = events.pending.filter(row => !handled.has(row) && !covered(row)), urgent = events.urgent?.filter(row => !handled.has(row));
  // A restart must not see this session's looks cleared with the wake that went with them still pending.
  const watched = kind === 'pass' && events.looks;
  if (watched || pending.length !== events.pending.length || people.length || urgent?.length !== events.urgent?.length) {
   const remaining = { ...peopleTaken(events, people, alone && startedAt), pending, urgent };
   if (watched) remaining.looks = looksAfter(watched, looked);
   await saveEvents(remaining);
   if (watched) nextLooks = 0;
  }
  // Known from here on in this process even if it cannot be saved, so a failed save never starts pass after pass.
  if (installed && (kind === 'pass' || kind === 'setup') && !installs.acknowledged.includes(installed)) {
   installs = acknowledge(installs, installed);
   await save(installFile, installs).catch(() => console.error('The Business starter could not save its installation record.'));
  }
 };
 // No wake is acknowledged and no next time set until a session actually succeeds.
 const stopWorker = async (paused = false) => {
  // Capture success before cancellation. A worker can handle TERM and exit zero.
  const running = [beside, worker].filter(Boolean).map(active => ({ active,
   finished: active.done && active.code === 0 && (active.event || active.toolEvents || active.kind === 'pass') }));
  for (const { active } of running) active.stop();
  // All end within one grace period; their wakes are saved one at a time (each rewrites starter-events.json).
  for (const { active, finished } of running) {
   await active.completed;
   if (finished) {
    try { await finishPass(active, { paused, handover: lastRead }); }
    catch { console.error('The Business starter could not save its completed wake.'); return; }
   }
   if (active === beside) beside = undefined; else if (active === worker) worker = undefined;
  }
 };
 const begin = (kind, work, fields = {}) => {
  const active = { ...work, ...fields, kind, startedAt: Date.now(), done: false, code: -1 };
  work.completed.then(code => {
   active.readOnly = kind === 'setup' && code === readOnly;
   active.code = active.readOnly ? 0 : code;
   active.done = true;
  });
  return active;
 };
 // A session that failed or worked, told once each way (stuck.mjs). What cannot be said now is said after the next session.
 const noteEnd = async (active, worked) => {
  try {
   const noted = noteSession(events, active, worked);
   if (noted !== events) await saveEvents(noted);
   if (!stuckReport(events.failing, active, [])) return;
   const handover = await business('read_handover'), { sessions = [] } = handover;
   if (ownerState(handover) === 'stopped') return;
   await business('session.report', stuckReport(events.failing, active, sessions, packVersion));
   await saveEvents(worked ? forget(events, active.kind) : noteTold(events, active.kind));
   console.log(`${new Date().toISOString()} The Business was told that ${worked ? 'sessions run again' : 'the helper is stuck'}.`);
  } catch (error) {
   if (!stop.signal.aborted) console.error(`${new Date().toISOString()} The Business starter (${process.pid}) could not report how its sessions end (${failure(error)}).`);
  }
 };
 // A setup that ended while this starter's own start is still the Business's newest word on it: say so now, not when the next one
 // replaces it. Only the id the Business gave that start when it kept it (`report`, decimal text) tells it from an agent's own `started`,
 // even one at the same time; a Business that gave none gets no such close. One try: a report that landed since stands (--if-newest), and
 // after an unknown answer the next attempt replaces this one all the same. Once the fault is told, that stands for it. Nothing is said of
 // a group that could not be ended.
 const noteSilentSetup = async ({ pid, session, start, readOnly }, newest) => {
  if (events.failing?.manager?.told || typeof start !== 'string' || !/^[1-9]\d*$/.test(start) || newest?.report !== start || pid && groupAlive(pid)) return;
  const words = 'This setup attempt ended before it reported any progress.' + (readOnly ? ' Codex on this computer is set to only read files, so it could not do the setup.' : '');
  try {
   await report(session, 'stopped', words, '--if-newest', start);
  } catch (error) {
   if (!stop.signal.aborted) console.error(`${new Date().toISOString()} The Business starter (${process.pid}) did not close a setup that ended without a report (${failure(error)}).`);
  }
 };
 // Asks at once again for the tools a session has to pair, or for those the owner has to add (`owner`).
 const askTools = owner => {
  for (const [key, row] of unpaired) if (row.owner === owner) { unpaired.delete(key); nextToolPoll.delete(key); }
  askAgain(offers, owner);
 };
 // A key the owner saved or took away counts at once, for every tool.
 const noteKeyFiles = async () => {
  const now = await ownKeysNow(config);
  if (now === ownKeys) return;
  ownKeys = now;
  access.clear(); unpaired.clear(); nextToolPoll.clear(); offers.clear();
  console.log(`${new Date().toISOString()} The owner's own keys on this computer changed: ${now ? `kept for ${now.replace(/ [^,]*/g, '')}` : 'none is kept'}.`);
 };
 // What is wrong with the owner's own key, or that one is needed, is told once, and once more when it is over.
 const tellOwnKeys = async () => {
  for (const { app, row, args } of ownKeyReports(events, apps ?? [])) {
   const { [app]: before, ...others } = events.ownKeys;
   const kept = next => saveEvents({ ...events, ownKeys: { ...others, ...next && { [app]: next } } });
   try { await business('session.report', args); } catch (error) {
    if (error.ended || stop.signal.aborted) throw error;
    console.error(`${new Date().toISOString()} The Business starter (${process.pid}) could not tell the owner about their key for ${app} (${failure(error)}).`);
    await kept({ ...before, after: Date.now() + retryMs });
    continue;
   }
   await kept(row);
   console.log(`${new Date().toISOString()} The owner was told about their key for ${app} (${row ? row.code : 'it works'}).`);
  }
 };
 const settle = async (active, handover) => {
  const { kind, code, event } = active;
  if (code === 0 && kind !== 'release') askTools(false);
  if (code === 0) await finishPass(active, { handover });
  else if (code === launcherDeferred && kind === 'release') nextRelease = 0;
  else if (code === exhausted && kind === 'release') nextRelease = Math.min(nextRelease, await poolReadyAt(config));
  else if (code !== exhausted && code !== cutShort && code !== busy && (kind === 'pass' || kind === 'beside' || event)) retryAt = Date.now() + retryMs;
  if (kind !== 'release' && !deferred.has(code)) await noteEnd(active, code === 0);
 };
 const lookAtHealth = async () => {
  const health = await watchTools(apps), noted = noteAlerts(events, healthLook(events, health));
  nextHealth = Date.now() + healthMs;
  if (noted !== events) await saveEvents(noted);
 };
 // One poll of these doors: what it says goes to the receipt and the log, and what it found to the saved events. Answers
 // the tools it could read.
 const watch = async sources => {
  for (const { key, every = toolPollMs } of sources) nextToolPoll.set(key, Date.now() + every);
  const results = await pollToolEvents(sources, looks, access, stop.signal, events);
  if (stop.signal.aborted) return new Set();
  const at = new Date().toISOString();
  for (const result of results) {
   if (result.ended) throw Object.assign(Error('Business disconnected this computer.'), { ended: true });
   const { key, tool, readable, code, every } = result, reason = readable ? null : result.reason;
   if (every) nextToolPoll.set(key, Date.now() + every);
   const owner = code === 'tool_not_chosen';
   if (owner || code === 'seed_token_unavailable') {
    const wait = owner ? unpairedMs : Math.min(unpairedMs, 2 * (unpaired.get(key)?.wait ?? toolPollMs / 2));
    unpaired.set(key, { wait, owner });
    nextToolPoll.set(key, Date.now() + wait);
   } else unpaired.delete(key);
   const watched = receipt.watches[tool] ??= { polls: 0, fulfilled: 0, fulfilled_at: null, failed_at: null, reason: null };
   Object.assign(watched, { polls: watched.polls + 1 }, readable ? { fulfilled: watched.fulfilled + 1, fulfilled_at: at, reason: result.unread ?? null } : { failed_at: at, reason });
   const state = readable ? 'readable' : code ?? reason;
   if (available.get(key) !== state) {
    console.log(`${at} The ${tool} tool watch (starter ${process.pid}) is ${readable ? 'reading the paired door' : `waiting for a readable paired door (${reason})`}.`);
   }
   available.set(key, state);
  }
  await save(watchFile, receipt).catch(() => console.error('The Business starter could not save its tool watch receipt.'));
  const noted = noteOwnKeys(noteAlerts(events, doorLook(available)), results);
  const detected = results.filter(result => result.people).reduce(queuePeople, queueToolEvents(noted, results, beside?.toolEvents));
  if (detected !== events) await saveEvents(detected);
  const feed = sources.findIndex(customerFeed);
  if (feed >= 0) {
   const { key, readable, every } = results[feed];
   customersWait = readable ? 0 : Math.min(retryMs, 2 * customersWait || toolPollMs);
   if (!unpaired.has(key)) nextToolPoll.set(key, readable ? nextLook(every, events.customers?.seen) : Date.now() + customersWait);
   customersAt = nextToolPoll.get(key);
  }
  return new Set(results.filter(result => result.readable).map(({ tool }) => tool));
 };
 const noteRer = async () => {
  const noted = queueRerVersion(await versionOf(config.rer), events);
  if (noted !== events) await saveEvents(noted);
 };
 const launcherReady = async () => {
  if (Date.now() < launcherRetryAt) return false;
  const check = updateRer(config, '--request-latest');
  const cancel = () => check.stop();
  stop.signal.addEventListener('abort', cancel, { once: true });
  try {
   if (await check.completed === 0) return true;
   launcherRetryAt = Date.now() + retryMs;
   return false;
  } finally { stop.signal.removeEventListener('abort', cancel); }
 };
 try {
  if (immediateReleases) await noteRer();
  // A turn comes early where a look at the customers is due before it.
  const nextTurn = () => customersAt > Date.now() ? Math.min(pollDelay, Math.max(1000, customersAt - Date.now())) : pollDelay;
  for (let wait = 0; !stop.signal.aborted; wait = nextTurn()) {
   await delay(wait, undefined, { signal: stop.signal }).catch(error => { if (!stop.signal.aborted) throw error; });
   if (stop.signal.aborted) break;
   // Every turn first has its temp folder: a clean-up outside the seal may have removed it while the starter waited.
   if (!await keepSealTemp()) {
    console.error(`${new Date().toISOString()} The Business starter (${process.pid}) cannot make its seal's temp folder again here; it restarts through seal.py.`);
    process.exitCode = restart;
    return;
   }
   let readHandover = false;
   // A read begun before the runner ended can still show requests it answered or omit its final setup report.
   const workerEnded = worker?.done, working = [worker, beside].some(active => active && !active.done);
   try {
    const handover = await business('read_handover');
    const owner = ownerState(handover);
    lastRead = handover;
    if (stop.signal.aborted) break;
    readHandover = true;
    pollDelay = pollMs;
    if (resting !== (owner === 'paused')) {
     resting = !resting;
     if (owner !== 'stopped') console.log(`${new Date().toISOString()} The owner ${resting ? 'paused new sessions. What comes in waits for Resume' : 'resumed: sessions start again'}.`);
    }
    if (owner === 'stopped') {
     await stopWorker(true);
     if (previous && !previous.paused) {
      await saveProgress({ ...previous, paused: true }).catch(() => {
       console.error('The Business starter could not save its pause state.');
      });
     }
     continue;
    }
    // A publisher's answer to a held release reaches the manager through the record it reads (wakes.mjs).
    const holds = immediateReleases && await read(join(config.folder, 'passes', 'release-dispositions.json'));
    const intake = holds && await readText(join(recordOf(config.folder), 'manager-jobs.md'));
    const requested = queueRequests(handover, queueWakes(handover, events, immediateReleases));
    const queued = intake ? queueReleaseAnswers(intake, holds, requested) : requested;
    if (queued !== events) await saveEvents(queued);
    const sessions = Array.isArray(handover.sessions) ? handover.sessions : [];
    const setup = !previous && !sessions.some(row => row.session.startsWith('setup-') && row.state === 'finished');
    // A setup whose starter was lost keeps the pass lock past its own end; with setup done it is let go here. A live holder
    // (this starter's own setup among them) keeps its flock, so this lets go of nothing still running.
    if (!setup && await releaseEndedSetup(config)) {
     console.log(`${new Date().toISOString()} The Business starter (${process.pid}) released the pass lock of a setup that ended without its starter.`);
    }
    // An update a session just made can answer an urgent fault still queued: look again before it wakes another.
    // Once setup is done, the tools it left are listed at once, and who came to one of them since then is heard (setUpAt, people.mjs).
    const setUp = !setup && events.firstWatch && !events.firstWatch.apps;
    let left;
    if (setUp || Date.now() >= nextApps || (worker?.done && [...events.pending, ...events.urgent ?? []].some(row => row.reason === 'urgent'))) {
     try {
      const listed = await business('installations.list');
      if (Array.isArray(listed?.apps)) left = apps = listed.apps;
     } catch (error) { if (error.ended) throw error; }
     nextApps = Date.now() + healthMs;
    }
    if (setUp) {
     const at = events.firstWatch.at ?? (Date.parse(sessions.find(row => row.session.startsWith('setup-') && terminal.has(row.state))?.at) || Date.now());
     await saveEvents({ ...events, firstWatch: { at, ...left && { apps: left.map(({ app }) => app) } } });
    }
    if (!setup && apps) {
     if (Date.now() >= nextUrgent) {
      nextUrgent = Date.now() + urgentMs;
      urgent = await readUrgent(stop.signal) ?? urgent;
     }
     const found = urgent ? queueUrgent(urgent, installedVersions(apps, { rer: await versionOf(config.rer), harness: packVersion }), events) : events;
     if (found !== events) await saveEvents(found);
    }
    if (stop.signal.aborted) break;
    const picked = JSON.stringify((handover.wanted ?? []).filter(row => row.owner_chosen).map(row => row.listing));
    if (picked !== chosen) { chosen = picked; askTools(true); }
    await noteKeyFiles();
    if (!setup && await findOffers(apps, offers, unpaired, looks, access, stop.signal)) {
     // A tool that showed the owner's key nothing until they set rules is read the right way at once.
     for (const app of Object.keys(events.ownKeys ?? {})) if (offers.get(app)?.read) nextToolPoll.delete(app);
     receipt.offers = Object.fromEntries([...offers].map(([app, { read, reason }]) => [app, reason ? { read, reason } : { read }]));
    }
    if (stop.signal.aborted) break;
    const sources = toolSources(apps, offers);
    // The help desk tells the Business of a customer's message, and this read of the handover already says so: look at once.
    const heard = JSON.stringify((handover.number_reports ?? []).filter(({ type }) => type === 'product.ticket_opened' || type === 'product.customer_reply'));
    if (reported !== undefined && heard !== reported) for (const source of sources) if (customerFeed(source) && !unpaired.has(source.key)) nextToolPoll.delete(source.key);
    reported = heard;
    const dueSources = setup ? [] : sources.filter(({ key }) => Date.now() >= (nextToolPoll.get(key) ?? 0));
    const readNow = dueSources.length ? await watch(dueSources) : new Set();
    if (stop.signal.aborted) break;
    await tellOwnKeys();
    const nobodySignedIn = await noteSignIn(handover, [beside, worker]);
    if (stop.signal.aborted) break;
    if (beside?.done) {
     await settle(beside, handover);
     beside = undefined;
    }
    if (worker?.done && (worker.kind === 'release' || workerEnded)) {
     const { kind, session, code } = worker;
     if (kind === 'setup') {
      const last = sessions.find(row => row.session === session), state = last?.state;
      const worked = terminal.has(state) && code === 0;
      if (worked) await finishPass(worker);
      // At its last connection's limit: the wait for it is told below, not five minutes later.
      else if (code !== exhausted && code !== cutShort) retryAt = Date.now() + retryMs;
      if (!deferred.has(code)) {
       await noteEnd(worker, worked);
       if (!worked) await noteSilentSetup(worker, last);
      }
      worker = undefined;
      // Only a finished report for this setup makes this turn's setup decision safe for a queued request.
      if (code !== 0 || state !== 'finished' || !events.pending.some(row => row.reason === 'owner_request')) continue;
     } else {
      await settle(worker, handover);
      worker = undefined;
     }
    } else if (worker?.kind === 'pass') observeAnswers(worker.seen, handover);
    if (!worker) {
     const waited = queueWaited(handover, events, await nextSession(config.folder));
     if (waited !== events) await saveEvents(waited);
    }
    if (resting) continue;
    // Only immediate intake checks before setup. An existing request can still drain in either mode.
    const setupDeferred = immediateReleases && setup && companyLauncher && !worker && !await launcherReady();
    if (stop.signal.aborted) break;
    // The installer consumes a request after its attempt. A request left behind by a busy lock or running specialists is still due.
    const asked = worker || beside ? null : await lstat(join(config.folder, 'work', 'rer-update')).catch(() => null);
    if (asked?.isFile()) {
     const unlock = await takeLock(config);
     if (unlock) {
      await unlock();
      // A sealed starter cannot write sandbox/rer: it ends here and the service starts it again through seal.py.
      if (process.env.STARTER_SEALED) { process.exitCode = restart; return; }
      await updateRer(config).completed;
      launcherRetryAt = 0;
      if (immediateReleases) await noteRer();
     }
    }
    if (setupDeferred) continue;
    if ((!worker || !beside) && Date.now() >= retryAt) {
     if (apps && Date.now() >= nextHealth) await lookAtHealth();
     if (stop.signal.aborted) break;
     const watchConfigured = immediateReleases && existsSync(join(config.folder, 'release-watch.json'));
     const readyAt = await poolReadyAt(config);
     const untilReady = readyAt - Date.now();
     if (untilReady > 0) {
      pollDelay = Math.min(pollDelay, untilReady);
      // Every connection is out of quota: the Business says so once, with the time work starts again.
      // A setup it cut short says so itself, once its agent has ended: the newest one, still started or working.
      if (untilReady > tellLimitMs && readyAt !== toldLimit && worker?.kind !== 'setup') {
       const until = new Date(readyAt).toISOString();
       const last = setup && sessions.find(row => row.session.startsWith('setup-'));
       const cut = last && ['started', 'working'].includes(last.state) ? last : undefined;
       try {
        await report(cut?.session ?? `agent-limits-${Math.round(readyAt / 1000)}`, 'waiting', `Every AI account this company may use is at its limit. Work starts again by itself on ${until.slice(0, 10)} at ${until.slice(11, 16)} UTC.`,
         ...cut?.report ? ['--if-newest', cut.report] : []);
        toldLimit = readyAt;
        console.log(`${new Date().toISOString()} Every agent connection is at its limit until ${until}.`);
       } catch (error) { if (error.ended) throw error; }
      }
      // Keep polling public release metadata on schedule while every agent is cooling down.
      if (!worker && !setup && watchConfigured && Date.now() >= nextRelease) {
       nextRelease = Math.min(Date.now() + releaseMs, readyAt);
       worker = begin('release', watchReleases(config, true));
      }
      continue;
     }
     if (nobodySignedIn && !worker && !beside) continue;
     // The second look (alerts.mjs): what its tool no longer lists as open leaves the queue, and waits for the next session.
     const stood = () => events.pending.filter(row => row.reason === 'tool_event' && !(Date.parse(row.found) > Date.now() - secondLookMs)).slice(0, 10);
     let toolEvents = setup || beside ? [] : stood();
     const again = sources.filter(source => !source.people && !dueSources.includes(source) && toolEvents.some(({ tool }) => tool === source.tool));
     if (again.length) {
      await watch(again);
      if (stop.signal.aborted) break;
      toolEvents = stood();
     }
     if (toolEvents.length || (!setup && !beside && leftCut(config, 'specialist'))) beside = begin('beside', runBeside(config, toolEvents), { toolEvents });
     if (worker) continue;
     // A finished setup can already be in the Business when a starter restarts before saving its local snapshot.
     const firstManagement = previous?.firstManagementPending || (!previous && !setup);
     const pending = events.pending.filter(row => row.reason !== 'tool_event' && (row.reason !== 'release' || (watchConfigured && !firstManagement)));
     const releasePending = watchConfigured && events.pending.some(row => row.reason === 'release');
     if (stop.signal.aborted) break;
     // The second look at what has failed for a minute, just before its session.
     const stands = standing(events.alerts ?? [], previous?.alerts);
     if (apps && stands.some(({ state }) => state === 'failed')) await lookAtHealth();
     const doors = sources.filter(({ key }) => stands.some(({ id }) => id === doorOf(key)));
     if (doors.length) await watch(doors);
     if (stop.signal.aborted) break;
     const dispositions = immediateReleases && await read(join(config.folder, 'passes', 'release-dispositions.json')) || {};
     const { reasons, next, early } = nextWork(handover, events.alerts, previous, Date.now(), releasePending, immediateReleases, dispositions);
     if (firstManagement) reasons.push('First management after setup: read what each tool saved and finish the first work still waiting');
     if (!setup && leftCut(config, 'manager')) reasons.push(cutReason);
     const watchDue = watchConfigured && Date.now() >= nextRelease;
     const [event] = pending;
     // What the manager would look at again (looks.mjs), when that is due and before any session that starts.
     const starting = Boolean(event || reasons.length);
     if (!setup && apps && event?.reason !== 'release' && (starting || Date.now() >= nextLooks)) {
      const made = await makeLooks(looksOf((await nextSession(config.folder)).lines, apps), events, looks, access, stop.signal);
      if (stop.signal.aborted) break;
      nextLooks = made.next;
      if (made.events !== events) await saveEvents(made.events);
     }
     const looked = setup ? [] : lookKeys(events.looks, starting);
     if (looked.length) reasons.push(...lookReasons(events.looks, starting));
     // People outside wake the manager too, and ride on any session about to start. Look again first, in every tool they come to
     // that this turn has not read since the last session ended: who came since the last look rides along, and what that session or
     // a person answered in the meantime wakes nobody. While a tool cannot be read, those waiting there alone start nothing.
     const woken = Boolean(event || reasons.length);
     let people = [];
     if (!setup && event?.reason !== 'release' && (woken || peopleDue(peopleWaiting(events), events) && Date.now() >= lookAt)) {
      const outside = sources.filter(source => source.people && !unpaired.has(source.key) && (working || !dueSources.includes(source)));
      const looked = new Set([...working ? [] : readNow, ...outside.length ? await watch(outside) : []]);
      if (stop.signal.aborted) break;
      if (peopleWaiting(events).some(({ tool }) => !looked.has(tool))) lookAt = Date.now() + toolPollMs;
      const readable = peopleWaiting(events, looked);
      if (woken) people = peopleWaiting(events).filter(row => looked.has(row.tool) || row.tool !== 'happytohelp');
      else if (peopleDue(readable, events)) people = readable;
     }
     const alone = people.length > 0 && !woken;
     // Messages alone get a session of their own kind. What else a session is told waits for the next ordinary one.
     const messages = alone && onlyMessages(people);
     if (people.length) reasons.push(peopleReason(people, alone && next.nextWakeAt));
     // Only setup and the ordinary manager acknowledge a pack. Read it here, once a session is due and before the
     // stop check, so a quiet poll, a message session and the release watcher need no walk of the installation.
     let installed;
     if (setup || (!messages && event?.reason !== 'release' && (event || reasons.length))) {
      installed = await harnessIdentity();
      if (!setup && !firstManagement && newInstall(installs, installed)) reasons.push(installReason);
     }
     // Whatever starts it, a session is told everything that failed since the last one that worked.
     if (!messages && (event || reasons.length)) {
      next.alerts = acknowledgedAlerts(events.alerts ?? [], previous?.alerts);
      reasons.push(...alertNotes(next.alerts, previous?.alerts));
     }
     if (stop.signal.aborted) break;
     // A saved snapshot means setup is done; a company that predates the starter seeds one (README).
     if (setup) {
      // Kept until setup is done, so that a restart, Pause or Stop meanwhile loses nobody.
      if (!events.firstWatch || events.firstWatch.at) await saveEvents({ ...events, firstWatch: {} });
      const lock = await takeSetupLock(config);
      if (lock) {
       if (lock.takenOver) console.log(`${new Date().toISOString()} The Business starter (${process.pid}) took over the pass lock of a setup that ended without its starter.`);
       const session = 'setup-' + randomUUID();
       let start;
       const earlier = sessions.find(row => row.session.startsWith('setup-') && row.state !== 'finished')?.session ?? '';
       try {
        // A Business that did not keep the mark (one without supersedes) protects nothing, so no agent runs under it.
        const kept = await startSetupSession(session, earlier);
        if (kept?.supersedes !== earlier) throw Object.assign(Error('Business did not keep supersedes.'), { tool: 'session.report', code: 'supersedes_not_kept' });
        start = kept.report;
       } catch (error) { await lock.unlock(); throw error; }
       if (stop.signal.aborted) { await lock.unlock(); break; }
       // The first session follows a finished setup at once.
       worker = begin('setup', startSetup(config, session, reasons, lock, earlier), { session, start, next, installed: installed.id });
      }
     } else if (event?.reason === 'release') {
      nextRelease = Date.now() + releaseMs;
      worker = begin('release', watchReleases(config), { event, next: previous && { ...previous, releases: next.releases, listed: next.listed } });
     } else if (event || reasons.length) {
      const { words, answered } = await nextSession(config.folder), open = openNow(handover, { work: !messages });
      const kept = early && { at: next.nextWakeAt, words, messages };
      const pass = { people, alone, kept, next, seen: { ...handoverSeen(handover), named: answered } };
      // Every other queued owner answer, new work or urgent fault rides on this session instead of waking one each.
      const also = [...events.pending.filter(row => row !== event && (handoverWakes.has(row.reason) || row.reason === 'urgent')), ...events.urgent ?? []];
      worker = messages ? begin('pass', runMessages(config, messageCalls(people), open), pass)
       : begin('pass', runPass(config, reasons, event, also, open), { ...pass, event, also, looked, installed: installed.id });
     } else {
      if (JSON.stringify(previous) !== JSON.stringify(next)) await saveProgress(next);
      if (watchDue && await launcherReady()) {
       nextRelease = Date.now() + releaseMs;
       worker = begin('release', watchReleases(config));
      }
     }
    }
   } catch (error) {
    if (error.ended) { console.log('Business disconnected this computer.'); return; }
    if (stop.signal.aborted) break;
    if (!readHandover) pollDelay = Math.min(retryMs, pollDelay * 2);
    console.error(`${new Date().toISOString()} The Business starter (${process.pid}) could not complete a check (${failure(error)}). It will retry.`);
   }
  }
 } finally {
  await stopWorker();
  process.off('SIGINT', finish);
  process.off('SIGTERM', finish);
 }
}

run(process.argv[2]).catch(() => { console.error('The Business starter could not load or save its private settings.'); process.exitCode = 1; });
