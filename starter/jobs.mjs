// The starter's side of a named manager job (skills/manage-on-schedule/manager_job.py): which jobs exist, its own pass,
// its outcome when the starter ends that pass or finds it orphaned, and the job's effect on the saved cursors.
// A company with no filed job (no passes/jobs) never reaches past jobsPresent.
import { execFile } from 'node:child_process';
import { existsSync } from 'node:fs';
import { readFile, readdir, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { promisify } from 'node:util';
import { childEnv } from './processes.mjs';

const exec = promisify(execFile);
// The python3 every other starter child finds (its settings' and the seal's PATH), and nothing else of their environment.
const lifecycle = (config, ...args) => {
 const { PATH } = childEnv(config);
 return exec('python3', ['-I', '-B', join(config.harness, 'skills', 'manage-on-schedule', 'manager-job.py'), ...args],
  { cwd: config.folder, env: { ...(PATH === undefined ? {} : { PATH }), RER_STARTER_SETTINGS: config.settingsFile }, timeout: 60_000 });
};
const folder = (config, job) => join(config.folder, 'passes', 'jobs', job);
const readJson = async path => {
 try { return JSON.parse(await readFile(path, 'utf8')); }
 catch (error) { if (error.code === 'ENOENT') return null; throw error; }
};
// Every job folder under passes/jobs, by id.
const jobId = /^[a-z0-9][a-z0-9-]{2,63}$/;
async function jobFolders(config) {
 try {
  return (await readdir(join(config.folder, 'passes', 'jobs'), { withFileTypes: true }))
   .filter(entry => entry.isDirectory() && jobId.test(entry.name)).map(entry => entry.name).sort();
 } catch (error) { if (error.code === 'ENOENT') return []; throw error; }
}

// A company with no filing has no passes/jobs, and the starter has nothing to start, settle or hold for it.
const jobsPresent = config => existsSync(join(config.folder, 'passes', 'jobs'));

// [{ id, state: unfiled|armed|unbound|dispatched|terminal, listing, stranded, limited_until }], or null for a company with no
// named job. unbound: filed, but the settings do not save the connection it was filed on exactly once as filed; it never
// starts and holds nothing back. stranded: a lost runner of the job left a lock, proven by the identity it recorded before
// taking it, or its claim on a job it took and never started, which reconcile holds. limited_until: an armed job's
// connection is at its limit until then (epoch seconds), so it is not due and other work goes on.
// While manager-job.py cannot answer, the receipts alone say what they can (receiptStatus): no job starts then.
const toldUnbound = new Set();
let toldUnavailable = false;
export async function jobStatus(config) {
 if (!jobsPresent(config)) return null;
 let answer;
 try { answer = JSON.parse((await lifecycle(config, 'status', config.folder)).stdout); }
 catch (error) {
  if (!toldUnavailable) console.error(`${new Date().toISOString()} The Business starter cannot read its filed jobs' status (${error.code ?? error.name}); none starts and other work goes on.`);
  toldUnavailable = true;
  return receiptStatus(config);
 }
 toldUnavailable = false;
 const { invalid, jobs } = answer;
 if (invalid) console.error('The Business starter cannot read the connections its settings save; no filed job starts.');
 for (const job of jobs) {
  if (job.state !== 'unbound' || toldUnbound.has(job.id)) continue;
  toldUnbound.add(job.id);
  console.error(`${new Date().toISOString()} Filed manager job ${job.id} waits: the settings do not save the connection it was filed on; other work goes on.`);
 }
 return jobs;
}

// What the receipts show without manager-job.py: a terminal job is settled as usual; a started one, or one with a runner's
// lock record (a live runner of a former starter, or what a lost one left), is dispatched or stranded, so the starter
// waits on its reconcile instead of starting anything beside it. Nothing is ever armed.
async function receiptStatus(config) {
 const jobs = [];
 for (const id of await jobFolders(config)) {
  const dir = folder(config, id), has = name => existsSync(join(dir, name));
  const state = has('terminal.json') ? 'terminal' : has('dispatched.json') ? 'dispatched' : 'filed';
  const stranded = (await readdir(dir)).some(name => /^lock-.*\.json$/.test(name));
  jobs.push({ id, state, listing: null, stranded });
 }
 return jobs;
}

// The pass ended by Stop or by the starter's own shutdown: held, silently, once. Never retried.
export async function endJob(config, job, reason) {
 await lifecycle(config, 'end', config.folder, job, reason);
}

// A started job this starter does not run: a runner gone (a crash or restart) is held as ambiguous; an orphan whose
// starter is gone is ended and held. Under Stop any such runner is ended and the job held as stopped. Never reported.
// Then a claim a lost or stopped runner took and never started is held, and the locks it left released, by proof only.
export async function reconcileJobs(config, stopped = false) {
 await lifecycle(config, 'reconcile', config.folder, ...(stopped ? ['stopped'] : []));
}

// What the job's comparison reads of a choice: its tool, the owner's words and why, its source, and its release.
const fields = ['listing', 'words', 'source_url', 'keep', 'reason', 'replaces', 'replaces_from', 'owner_workflow', 'version', 'source_revision', 'selection_held'];
const project = rows => rows.map(row => JSON.stringify(fields.map(field => row?.[field] ?? null))).sort();
const list = value => Array.isArray(value) ? value : [];
// The rows a job's own effect can be: those of the one tool it may add, or every choice for a job that names no tool.
const inScope = (row, listing) => listing === null || row?.listing === listing;
const scoped = (rows, listing) => list(rows).filter(row => inScope(row, listing));
const same = (a, b) => Array.isArray(a) && Array.isArray(b) && a.length === b.length && a.every((row, index) => row === b[index]);

// After a job's terminal, once: its effect is what changed in its rows (its listing's, or every choice for a job that
// names no tool) between the Business's choices at dispatch and the first read after it ended. None: reconciled as
// unchanged, and every other change, made before or during the job, wakes as usual. Otherwise it is held: a row the job
// appears to have appended is never taken by its shape, since the owner adding the same tool meanwhile looks the same.
// Only the append reply's appended.{listing, selection_id} from the committed batch, matched to this manager's handover
// row, would show it was the job's, and no reply reaches the starter from the pass. hold.json records those rows as they
// were before the job (kept) and as it left them (held); jobView keeps them quiet.
export async function settleJob(config, job, handover) {
 const dir = folder(config, job.id);
 if (existsSync(join(dir, 'reconciled.json')) || existsSync(join(dir, 'hold.json'))) return;
 const dispatched = await readJson(join(dir, 'dispatched.json'));
 const at = new Date().toISOString();
 // Held before it started (its claim interrupted or stopped): no agent ran, so it moved nothing and holds nothing.
 if (!dispatched) {
  await writeFile(join(dir, 'reconciled.json'), JSON.stringify({ result: 'not_started', at }) + '\n', { flag: 'wx', mode: 0o600 });
  return;
 }
 const listing = typeof dispatched.listing === 'string' ? dispatched.listing : null;
 const kept = scoped(dispatched.wanted_before, listing), held = project(scoped(handover.wanted, listing));
 if (same(project(kept), held)) {
  await writeFile(join(dir, 'reconciled.json'), JSON.stringify({ result: 'unchanged', at }) + '\n', { flag: 'wx', mode: 0o600 });
  return;
 }
 const result = listing !== null && Array.isArray(dispatched.wanted_before) && kept.length === 0 && held.length === 1 ? 'append_unproven' : 'non_exact';
 await writeFile(join(dir, 'hold.json'), JSON.stringify({ result, listing, kept, held, at }) + '\n', { flag: 'wx', mode: 0o600 });
}

// The Business's choices as the wakes read them (nextWork). While a held job's rows are exactly as it left them, they
// read as they were before it, so the job's own unproven effect wakes nothing and is never saved as seen. Every other row
// reads as it is: a choice or release the owner or anyone made before, during or after the job wakes as usual, also when
// it comes in the same read as the job's effect. The first read in which a job's rows are otherwise ends its hold for
// good (hold-ended.json, beside its receipts), so those rows coming back later, across any restart, wake like any change.
// Newest hold first: a later job on the same tool began from the rows an earlier one left.
export async function jobView(config, handover) {
 if (!Array.isArray(handover.wanted)) return handover;
 const holds = [];
 for (const id of await jobFolders(config)) {
  const dir = folder(config, id);
  if (existsSync(join(dir, 'hold-ended.json'))) continue;
  const hold = await readJson(join(dir, 'hold.json'));
  if (Array.isArray(hold?.kept) && Array.isArray(hold.held) && typeof hold.at === 'string') holds.push({ dir, ...hold });
 }
 let wanted = handover.wanted;
 for (const hold of holds.sort((a, b) => b.at.localeCompare(a.at))) {
  const listing = typeof hold.listing === 'string' ? hold.listing : null;
  if (same(project(scoped(wanted, listing)), hold.held)) wanted = [...wanted.filter(row => !inScope(row, listing)), ...hold.kept];
  else {
   await writeFile(join(hold.dir, 'hold-ended.json'), JSON.stringify({ at: new Date().toISOString() }) + '\n', { flag: 'wx', mode: 0o600 })
    .catch(error => { if (error.code !== 'EEXIST') throw error; });
  }
 }
 return wanted === handover.wanted ? handover : { ...handover, wanted };
}
