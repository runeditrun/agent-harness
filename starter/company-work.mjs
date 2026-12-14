import { execFile } from 'node:child_process';
import { createHash } from 'node:crypto';
import { lstat, readdir, readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';

const digest = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');
const rows = value => Array.isArray(value) ? value : [];
const key = value => typeof value === 'string' && /^[a-z0-9][a-z0-9._:-]{0,99}$/i.test(value);
export const toolKey = value => value === 'errors-workbench' ? 'spool' : value;

async function load(path) {
 try { return JSON.parse(await readFile(path, 'utf8')); }
 catch (error) { if (error.code === 'ENOENT') return null; throw error; }
}

export async function toolBooks(record) {
 const books = await readdir(join(record, 'tools'), { withFileTypes: true }).catch(error => {
  if (error.code === 'ENOENT') return [];
  throw error;
 });
 const runbooks = books.filter(entry => entry.isFile() && entry.name.endsWith('.md')).map(entry => entry.name.slice(0, -3)).sort();
 const hashes = await Promise.all(runbooks.map(async name => digest(await readFile(join(record, 'tools', name + '.md'), 'utf8'))));
 return { runbooks, revision: digest([runbooks, hashes]) };
}

async function existingRecord(record) {
 for (const file of ['manager-daily.md', 'manager-jobs.md']) {
  const path = join(record, file);
  try {
   const info = await lstat(path);
   if (!info.isFile() || !info.size) continue;
   if (file === 'manager-daily.md') return true;
   // A publisher reply belongs to release intake. A bare heading is no work.
   const intake = await readFile(path, 'utf8');
   if (intake.replace(/<!--[^]*?-->/g, '').replace(/^# Manager jobs\s*$/gmi, '').trim()) return true;
  } catch (error) { if (error.code !== 'ENOENT') throw error; }
 }
 return false;
}

// Old records predate structured handbacks. Discover them once, then compare only Business inputs.
// Report text, our own log, catalogue versions and release jobs must never drive a continuation.
export async function companyWork(folder, record, handover, apps, previous, next, reasons) {
 const local = await load(join(folder, 'handover.json'));
 const state = await load(join(folder, 'passes', 'company-work.json'));
 const { runbooks, revision } = await toolBooks(record);
 const wanted = rows(handover.wanted), installed = rows(apps);
 const tools = [...new Set([...wanted.map(row => row.listing || row.selection_id), ...installed.map(row => row.app),
  ...runbooks].filter(key).map(toolKey))].sort();
 const requests = rows(handover.requests).filter(row => row.state === 'open' ||
  (row.state === 'working' && row.taken_by_this_computer === true)).map(row => row.id).sort();
 const jobs = [local?.jobs, handover.jobs].filter(value => value && Object.keys(value).length);
 const choices = wanted.some(row => row.owner_workflow || row.replaces || row.selection_id || row.reason || row.words);
 const declared = jobs.length || runbooks.length || installed.length || choices || requests.length ||
  (!previous?.company && await existingRecord(record));
 const inventory = installed.map(row => [row.app, row.installation_id, row.address]).sort();
 // Ignore only the exact runbooks left by the last pass. Keep any outside
 // edits it started with due for review against the successful snapshot.
 const last = previous?.interrupted ?? previous?.company;
 const books = last?.revision === revision ? last.books : revision;
 const grants = rows(handover.grants).map(({id, mode, state, permissions, reaches}) => digest([id, mode, state, permissions, reaches])).sort();
 const sources = digest([books, grants, jobs, rows(handover.decision_answers).map(digest).sort(), handover.move_guidance]);
 const input = { sources, books, revision, inventory: apps ? digest(inventory) : previous?.company?.inventory,
  result: state?.revision };
 if (previous?.company || declared || state) {
  next.company = input;
  if (previous && !previous.company) reasons.push('Reconcile existing Business work and tool runbooks');
  else if (previous?.company && (sources !== previous.company.sources || input.inventory !== previous.company.inventory))
   reasons.push('Business work or installations changed');
 }
 // A daily pass or new Business work starts a fresh run, even alongside a result.
 const answers = rows(handover.wake).filter(row => row.reason === 'owner_answer' ||
  (row.reason === 'new_work' && !Object.hasOwn(handover, 'independent_new_work_at')));
 const inputs = [input.inventory, next.choices, next.outsideChoices, next.moves, next.access,
  requests, next.health, next.closedDoors, handover.independent_new_work_at,
  answers.map(row => row.at).sort()];
 const business = digest([sources, ...inputs]);
 const result = Boolean(previous?.company) && input.result !== previous.company.result;
 // Only nextWork advances dailyAt. Deferred release intake can also run as --daily.
 const daily = Boolean(previous) && next.dailyAt !== previous.dailyAt;
 if (result) {
  const fresh = daily || state?.cycle !== business;
  if (state?.pause && !state.invalid) {
   const action = fresh ? 'Plan afresh for this pass' : 'Write []';
   const note = previous.interrupted?.result === input.result
    ? 'check the company log for this pause and add the explanation only if missing'
    : 'record why once in the company log';
   reasons.push(`Specialist assignments paused. Reconcile results in passes/company-work.json and ${note}. ${action}`);
  } else if (state?.pause && !fresh) {
   reasons.push('Repair the paused plan with [] without repeating the stop note');
  } else {
   reasons.push('Reconcile specialist results and continue open Business work. Check steps and skipped in passes/company-work.json');
  }
 }
 // Historical progress belongs only to the single chance to repair an invalid plan.
 const progress = Object.entries(state?.steps ?? {}).filter(([, row]) => ['done', 'advanced'].includes(row.state))
  .map(([id]) => id).sort();
 const scope = { tools, change: digest([sources, progress, ...inputs]), business, daily };
 // Older dispatchers could drop a successor without changing the result cursor.
 // Use the same admission rules once, before acknowledging the upgrade in the normal snapshot.
 if (next.company) {
  input.reviewed = true;
  if (state && !state.plan && !previous?.company?.reviewed) {
   const runner = fileURLToPath(new URL('../skills/manage-on-schedule/company_work.py', import.meta.url));
   const { stdout } = await promisify(execFile)('python3', ['-IB', runner, '--stranded'], {
    cwd: folder, timeout: 10_000, env: { ...process.env, RER_COMPANY_WORK: JSON.stringify(scope) },
   });
   if (stdout.trim()) reasons.push(`Reconcile unattempted work in passes/${stdout.trim()} against current inputs and replan only safe unfinished steps`);
  }
 }
 // Connect advances only owner_answer. A pre-upgrade starter may already have
 // acknowledged it, including during setup. Discover that work once independently.
 const at = rows(handover.wake).find(row => row.reason === 'owner_answer')?.at;
 if (handover.hosting === 'managed' && handover.primary_domain && typeof at === 'string' &&
     Number.isFinite(Date.parse(at)) && new Date(at).toISOString() === at) {
  const site = digest(handover.primary_domain);
  next.domain = digest([site, at, next.access, grants]);
  if (previous?.domain !== next.domain) reasons.push('Reconcile managed domain work after owner_answer');
  // Bind the locked checks to the approved pairing seen by this pass, including before the first addition.
  const live = rows(handover.grants).filter(row => row.state !== 'revoked');
  const [grant] = live;
  const pairing = live.length === 1 && grant.state === 'approved' && grant.transport === 'managed_proxy'
    ? digest([grant.id, grant.executor_id, grant.account_id, grant.permissions]) : null;
  return { ...scope, domain: { at, site, pairing, input: next.domain, day: next.dailyAt } };
 }
 return scope;
}
