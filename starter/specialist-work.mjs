// Each genuine source wake gets one private work item. Only the ordinary locked pass
// updates it. Concurrent producers can insert, but cannot replace a receipt or retry key.
import { createHash, randomUUID } from 'node:crypto';
import { link, mkdir, open, readdir, realpath, rename, rm } from 'node:fs/promises';
import { wakeKey as validWakeKey } from './native-draft-decision.mjs';
import { constants } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

export const seeds = new Set(['happytohelp', 'spool', 'lamp', 'uptime', 'oncall']);
const handlePattern = /^[a-f0-9]{64}$/;
const folder = company => join(company, 'passes', 'specialist-work');
const record = value => value && typeof value === 'object' && !Array.isArray(value);

export async function privateJson(path) {
 const file = await open(path, constants.O_RDONLY | constants.O_NOFOLLOW);
 try {
  const stat = await file.stat();
  if (!stat.isFile() || stat.uid !== process.getuid() || stat.mode & 0o077) throw Error('Private file required');
  return JSON.parse(await file.readFile('utf8'));
 } finally { await file.close(); }
}

function rowPath(company, handle) {
 if (!handlePattern.test(handle)) throw Error('Invalid wake');
 return join(folder(company), handle + '.json');
}

export const readWork = (company, handle) => privateJson(rowPath(company, handle));

export async function saveWork(company, handle, item, insert = false) {
 const file = rowPath(company, handle);
 const temp = file + '.' + randomUUID();
 const writer = await open(temp, 'wx', 0o600);
 try {
  try {
   await writer.writeFile(JSON.stringify(item) + '\n');
   await writer.sync();
  } finally { await writer.close(); }
  if (!insert) await rename(temp, file);
  else await link(temp, file).catch(error => { if (error.code !== 'EEXIST') throw error; });
 } finally { await rm(temp, { force: true }); }
}

// Work discovered through one project must not be reassigned if the seat
// later points to a different installation, sponsor or project.
export function spoolSourceBinding(admission, grantId) {
 if (admission?.operation !== 'spool.issues.update') return;
 const fields = [admission.issuer, admission.origin, admission.installationId, admission.businessId, admission.sponsorId, admission.project];
 if (grantId !== undefined) fields.push('issue-triage', admission.executorId, admission.sourceCommit, grantId);
 if (fields.every(value => typeof value === 'string' && value.length > 0)) {
  return createHash('sha256').update(JSON.stringify(fields)).digest('hex');
 }
}

export function draftCursor(key) {
 return createHash('sha256').update(key).digest('hex');
}

export async function enqueue(company, seed, at, cursor = '', { source, installer = false, incidentNote = false, draftWork, wakeKey } = {}) {
 const time = Date.parse(at);
 if (!seeds.has(seed) || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{3})?Z$/.test(at) ||
     !Number.isFinite(time) || new Date(time).toISOString() !== (at.includes('.') ? at : at.replace('Z', '.000Z')) ||
     time > Date.now() + (cursor ? 60_000 : 0) || (cursor && !handlePattern.test(cursor))) throw Error('Expected original event UTC');
 at = new Date(time).toISOString();
 if (incidentNote && (!['uptime', 'oncall'].includes(seed) || !cursor)) throw Error('Expected native incident observation');
 if (installer && !source) throw Error('Installer work requires its source');
 if (source !== undefined && (seed !== 'spool' || !handlePattern.test(source))) throw Error('Expected Spool source');
 // Older queue rows hold caller-generated retry keys. Never promote one to a
 // receiver-bound observation, even if its UTC and cursor happen to match.
 let identity = incidentNote ? [seed, 'incident-note', cursor] : [seed, at, cursor];
 if (draftWork !== undefined || wakeKey !== undefined) {
  if (seed !== 'happytohelp' || !handlePattern.test(draftWork) || !validWakeKey(wakeKey) ||
      cursor !== draftCursor(wakeKey)) throw Error('Expected native draft observation');
  identity = [seed, 'draft-work', at, cursor];
 }
 const handle = createHash('sha256').update(JSON.stringify(identity)).digest('hex');
 await mkdir(folder(company), { recursive: true, mode: 0o700 });
 await saveWork(company, handle, { seed, at, ...(cursor && { cursor }), ...(source && { source }), ...(incidentNote && { incidentNote }),
  ...(draftWork && { draftWork }), ...(installer && { installer }), key: wakeKey ?? randomUUID() }, true);
}

async function* workHandles(company) {
 const files = await readdir(folder(company)).catch(error => { if (error.code === 'ENOENT') return []; throw error; });
 for (const name of files) {
  if (name.endsWith('.json') && handlePattern.test(name.slice(0, -5))) yield name.slice(0, -5);
 }
}

// While automatic intake owns the workspace, retain old pending generic jobs
// for explicit reconciliation. A saved count can finish its original account.
export function draftRoute(item, admission) {
 if (Object.hasOwn(item, 'draftWork')) return Boolean(admission?.draftWork);
 return !Object.hasOwn(admission, 'draftWork') || Boolean(item.receipt);
}

export async function nextSpecialist(company, admissions, retryTimes, lastSeedTry, managedSpool = false) {
 let next;
 for await (const handle of workHandles(company)) {
  const retry = retryTimes.get(handle) ?? 0;
  if (retry > Date.now()) continue;
  const item = await readWork(company, handle);
  if (item.finished || !seeds.has(item.seed)) continue;
  if (item.seed === 'spool' && (managedSpool || item.installer)) {
   if (!managedSpool || item.installer !== true) continue;
  } else if (!admissions?.[item.seed]) continue;
  if (item.incidentNote && !admissions[item.seed].incidentNote) continue;
  if (item.seed === 'happytohelp' && !draftRoute(item, admissions.happytohelp)) continue;
  // Give each tool a turn even when one queue has many inaccessible older jobs.
  const last = lastSeedTry.get(item.seed) ?? 0;
  if (!next || last < next.last || (last === next.last &&
      (retry < next.retry || (retry === next.retry && item.at < next.at)))) {
   next = { handle, at: item.at, seed: item.seed, last, retry };
  }
 }
 return next;
}

async function cli(args) {
 const [action, seed, at] = args;
 if (action === 'queue' && args.length === 3) {
  const company = await realpath(process.cwd());
  // The installed path is fixed by the company seal. The caller's environment
  // cannot substitute a permissive settings file for this company.
  const settings = join(company, 'creds', 'rer-business', 'starter.json');
  if (await realpath(settings) !== settings) throw Error('Expected installed settings');
  const config = await privateJson(settings);
  if (await realpath(config.folder) !== company) throw Error('Wrong company');
  const seats = config.specialists, seat = seats?.[seed];
  if (seed === 'spool' && Object.hasOwn(config, 'spoolInstallerSetup')) {
   const { installerSpoolSeat } = await import('./spool-source.mjs');
   const { admission, source } = await installerSpoolSeat(config, settings, AbortSignal.timeout(25_000));
   if (Date.parse(at) < Date.parse(admission.observeAfter)) throw Error('Before Spool admission');
   return enqueue(company, seed, at, '', { source, installer: true });
  }
  if (!record(seats) || (Object.keys(seats).length && !(Object.hasOwn(seats, seed) && record(seat)))) throw Error('No private queue selection');
  if (seed === 'happytohelp' && (config.nativeDraftSetup || Object.hasOwn(seat ?? {}, 'draftWork'))) throw Error('Work comes from native intake');
  const source = seed === 'spool' ? spoolSourceBinding(seat) : undefined;
  if (seed === 'spool' && seat?.operation === 'spool.issues.update' && !source) throw Error('Missing project binding');
  return enqueue(company, seed, at, '', { source });
 }
 if (action === 'totals' && ['happytohelp', 'lamp', 'spool'].includes(seed) && args.length === 2) {
  const total = seed === 'spool' ? { acknowledged_issue_delta: 0 } : { persisted_draft_delta: 0 };
  if (seed === 'happytohelp') total.delivery_delta = 0;
  for await (const handle of workHandles(process.cwd())) {
   const item = await readWork(process.cwd(), handle);
   if (item.seed !== seed || !item.receipt) continue;
   for (const field of Object.keys(total)) total[field] += item.receipt[field];
  }
  console.log(JSON.stringify(total));
  return;
 }
 if (action === 'finish' && args.length === 1 && process.env.MANAGER_RUNNER_PID) {
  const company = process.cwd(), handle = process.env.RER_SPECIALIST_WORK;
  const item = await readWork(company, handle);
  if (!seeds.has(item.seed) || item.seed === 'happytohelp' || item.incidentNote || item.intent || item.receipt || item.runner !== process.env.MANAGER_RUNNER_PID) throw Error('Wrong pass');
  return saveWork(company, handle, { ...item, finished: true });
 }
 throw Error('Invalid command');
}

if (process.argv[1] && await realpath(process.argv[1]).catch(() => '') === fileURLToPath(import.meta.url)) {
 cli(process.argv.slice(2)).catch(() => { console.error('Specialist work could not be recorded.'); process.exitCode = 1; });
}
