// The starter's side of a named manager job (skills/manage-on-schedule/manager_job.py): which jobs exist, its own pass,
// its outcome when the starter ends that pass or finds it orphaned, and the job's effect on the saved cursors.
// A company whose settings name no job and that has no receipts or filing never reaches past jobsPresent.
import { execFile } from 'node:child_process';
import { existsSync } from 'node:fs';
import { readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { promisify } from 'node:util';
import { catalogueRelease, nextWork } from './wakes.mjs';

const exec = promisify(execFile);
const choicesChanged = 'The Business’s tool choices changed';
const lifecycle = (config, ...args) => exec('python3', ['-I', '-B', join(config.harness, 'skills', 'manage-on-schedule', 'manager-job.py'), ...args],
 { cwd: config.folder, env: { PATH: '/usr/bin:/bin', RER_STARTER_SETTINGS: config.settingsFile }, timeout: 60_000 });
const folder = (config, job) => join(config.folder, 'passes', 'jobs', job);
const readJson = async path => {
 try { return JSON.parse(await readFile(path, 'utf8')); }
 catch (error) { if (error.code === 'ENOENT') return null; throw error; }
};

async function jobsPresent(config) {
 if (existsSync(join(config.folder, 'passes', 'jobs'))) return true;
 const settings = await readJson(config.settingsFile);
 return settings?.jobs !== undefined;
}

// [{ id, state: unfiled|armed|unbound|dispatched|terminal, listing, stranded }], or null for a company with no named job.
// unbound: filed, but the settings do not name it with exactly the binding it was filed with; it never starts and holds
// nothing back. stranded: a lost runner of the job left a lock, proven by the identity it recorded before taking it, or
// its claim on a job it took and never started, which reconcile holds.
const toldUnbound = new Set();
export async function jobStatus(config) {
 if (!await jobsPresent(config)) return null;
 const { stdout } = await lifecycle(config, 'status', config.folder);
 const { invalid, jobs } = JSON.parse(stdout);
 if (invalid) console.error('The Business starter cannot read its filed jobs; none starts.');
 for (const job of jobs) {
  if (job.state !== 'unbound' || toldUnbound.has(job.id)) continue;
  toldUnbound.add(job.id);
  console.error(`${new Date().toISOString()} Filed manager job ${job.id} is not configured with the connection it was filed with; it waits and other work goes on.`);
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

// What the job's comparison reads of a choice: its tool, the owner's words and why, and its release.
const fields = ['listing', 'words', 'keep', 'reason', 'replaces', 'replaces_from', 'owner_workflow', 'version', 'source_revision', 'selection_held'];
const project = rows => rows.map(row => JSON.stringify(fields.map(field => row?.[field] ?? null)));
// Every cursor a choice moves (wakes.mjs nextWork): catalogue and outside choices, owner moves, and releases.
const choiceCursors = ['choices', 'outsideChoices', 'moves', 'releases'];
const pick = from => Object.fromEntries(choiceCursors.map(key => [key, from?.[key]]));
const sameCursors = (a, b) => choiceCursors.every(key => a[key] === b?.[key]);
const cursors = (handover, wanted, previous) => pick(nextWork({ ...handover, wanted }, {}, previous).next);

// After a job's terminal, once: the saved cursors move only when the Business's choices are exactly as they were before
// the job (no change at all) and nothing else moved them since they were saved. A row the job appears to have appended
// is never taken by its shape: the owner adding the same tool meanwhile looks the same. Only the append reply's
// appended.{listing, selection_id} from the committed batch, matched to this manager's handover row, would show it was
// the job's, and no reply reaches the starter from the pass, so such a change is held as append_unproven.
// A hold records the cursors it keeps (as saved) and the ones the Business showed after the job (applyHold). Other
// cursors and queued events are untouched.
export async function settleJob(config, job, handover, previous) {
 const dir = folder(config, job.id);
 if (existsSync(join(dir, 'reconciled.json')) || existsSync(join(dir, 'hold.json'))) return null;
 const dispatched = await readJson(join(dir, 'dispatched.json'));
 // Held before it started (its claim interrupted or stopped): no agent ran, so it moved nothing and holds nothing.
 if (!dispatched) {
  await writeFile(join(dir, 'reconciled.json'), JSON.stringify({ result: 'not_started', at: new Date().toISOString() }) + '\n', { flag: 'wx', mode: 0o600 });
  return null;
 }
 const before = dispatched?.wanted_before, after = handover.wanted;
 let result = 'non_exact', taken = null;
 if (Array.isArray(before) && Array.isArray(after) && previous) {
  const prior = project(before), now = project(after);
  const same = prior.length === now.length && prior.every((row, index) => row === now[index]);
  const appended = now.length === prior.length + 1 && prior.every((row, index) => row === now[index])
   && typeof dispatched.listing === 'string' && after.at(-1)?.listing === dispatched.listing
   && !before.some(row => row?.listing === dispatched.listing);
  const residual = cursors(handover, appended ? after.slice(0, -1) : after, previous);
  const untouched = sameCursors(residual, previous);
  if (same && untouched) {
   result = 'unchanged';
   taken = cursors(handover, after, previous);
  } else if (appended && untouched) result = 'append_unproven';
 }
 const at = new Date().toISOString();
 if (taken) await writeFile(join(dir, 'reconciled.json'), JSON.stringify({ result, at }) + '\n', { flag: 'wx', mode: 0o600 });
 else await writeFile(join(dir, 'hold.json'), JSON.stringify({ result, kept: pick(previous), held: cursors(handover, after, previous), at }) + '\n', { flag: 'wx', mode: 0o600 });
 return taken;
}

// Every job's hold.json: what its effect keeps down.
export async function heldCursors(config, jobs) {
 const holds = [];
 for (const job of jobs ?? []) {
  const hold = await readJson(join(folder(config, job.id), 'hold.json'));
  if (hold) holds.push(hold);
 }
 return holds;
}

// A hold keeps a wake down, and its saved cursors as they were, only while nothing moved since the job: the saved cursors
// are still the ones it kept and the Business shows exactly what it showed after the job. The first other change, the
// owner's or anyone's, wakes as usual and is saved, and the hold no longer matches.
const holdGroups = [[['choices', 'outsideChoices', 'moves'], choicesChanged], [['releases'], catalogueRelease]];
export function applyHold(work, holds, previous) {
 let { reasons, next } = work;
 for (const [keys, reason] of holdGroups) {
  const held = holds.some(hold => keys.every(key => previous?.[key] === hold.kept?.[key] && next[key] === hold.held?.[key])
   && keys.some(key => hold.held?.[key] !== hold.kept?.[key]));
  if (!held) continue;
  reasons = reasons.filter(row => row !== reason);
  next = { ...next, ...Object.fromEntries(keys.map(key => [key, previous?.[key]])) };
 }
 return { ...work, reasons, next };
}
