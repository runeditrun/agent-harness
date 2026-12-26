import { createHash } from 'node:crypto';
import { alertReasons } from './alerts.mjs';

// The loop this snapshot was written by. A company new to this loop (a first connection, a finished setup, or a snapshot
// from an earlier loop) has a session due at once; after that the manager chooses when it runs next (main.mjs, nextWakeAt).
export const loop = 'thin-1';
const fingerprint = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');
const empty = fingerprint([]);
const list = value => Array.isArray(value) ? value : [];
const eventKinds = new Set(['new_work', 'owner_answer', 'release']);
export const releaseWakes = new Set(['release', 'release_answer', 'rer_updated']);
export const catalogueRelease = 'A tool’s published release changed';
export const chosenReason = 'The time you chose for your next session';
export const unsetReason = 'No time is set for your next session: choose the work, and the next time';
export const firstReason = 'First session on this harness: read the role and the record, and choose the work';
export const cutReason = 'Your last session was cut off in the middle: go on with what it left';
const requestId = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

function queueWake(events, reason, at, cursor = reason) {
 if (typeof at !== 'string') return events;
 const time = Date.parse(at);
 if (!Number.isFinite(time) || new Date(time).toISOString() !== at || time <= (events.seen[cursor] ?? -Infinity)) return events;
 const pending = events.pending.some(row => row.reason === reason && row.at === at)
  ? events.pending : [...events.pending, { reason, at }];
 return { ...events, seen: { ...events.seen, [cursor]: time }, pending };
}

// When the owner last answered something that a session must hear of. The owner_answer wake moves for every answer; a Business that has
// independent_owner_answer_at moves that one for each of them but a held call its tool then carried out. Null: no such answer yet.
export function ownerAnsweredAt(handover) {
 const at = handover.independent_owner_answer_at;
 return typeof at === 'string' || at === null ? at : list(handover.wake).find(row => row?.reason === 'owner_answer')?.at;
}

export function queueWakes(handover, events, immediateReleases = false) {
 const independent = Object.hasOwn(handover, 'independent_new_work_at');
 let updated = events;
 // The daily intake rediscovers releases and reads saved answers. Preserve every independent queued event.
 if (!immediateReleases && events.pending.some(row => releaseWakes.has(row.reason))) {
  updated = { ...events, pending: events.pending.filter(row => !releaseWakes.has(row.reason)) };
 }
 for (const row of list(handover.wake)) {
  if (!eventKinds.has(row?.reason) || (independent && row.reason === 'new_work')) continue;
  if (row.reason === 'release' && !immediateReleases) continue;
  updated = queueWake(updated, row.reason, row.reason === 'owner_answer' ? ownerAnsweredAt(handover) : row.at);
 }
 if (!independent) return updated;
 // An offline starter can still see pre-upgrade work, using the same checkpoint as an old handover.
 updated = queueWake(updated, 'new_work', handover.legacy_new_work_at);
 // The legacy checkpoint can be newer than an independent signal.
 return queueWake(updated, 'new_work', handover.independent_new_work_at, 'independent_new_work');
}

// Older company reviews name a tool's approval id at the end of the ask.
export const heldId = (kind, reference) => kind === 'company_review'
 ? /[0-9a-f]{8}(?:[ -][0-9a-f]{4}){3}[ -][0-9a-f]{12}$/.exec(reference)?.[0].replaceAll(' ', '-') : undefined;

// Both waiting and answered name only an id. Even two rows without native references can belong to different installations.
export function heldById(handover) {
 const calls = new Map();
 const add = (id, row) => { if (id) calls.set(id, calls.has(id) ? null : row); };
 for (const row of list(handover.open_asks)) add(heldId(row.class, row.reference), row);
 for (const row of list(handover.held_call_answers)) add(row?.approval_id, row);
 return calls;
}

// A session that goes on once a held call is carried out names it in next-session, `waiting <approval id>`: that yes moves no time of its
// own (ownerAnsweredAt). Read while no manager session runs, so one that came before the line was written counts too. events.waits keeps
// each until its yes, whatever later sessions write there, and one that is over for as long as the line still stands.
export function queueWaited(handover, events, { waiting, answered }) {
 const before = events.waits ?? {}, waits = {}, pending = [...events.pending];
 const calls = heldById(handover);
 for (const id of new Set([...Object.keys(before), ...waiting.filter(id => requestId.test(id))])) {
  if (before[id] === 'over' && !waiting.includes(id)) continue;
  const call = calls.get(id), named = call !== null && answered.includes(id);
  const done = call?.approval_id === id && call.outcome === 'executed';
  waits[id] = before[id] === 'over' || named || done ? 'over' : 'open';
  if (before[id] !== 'over' && !named && done) pending.push({ reason: 'owner_answer', at: call.at, waited_for: id });
 }
 return JSON.stringify(waits) === JSON.stringify(before) ? events : { ...events, waits, pending };
}

// Each open request the Business lists queues one pass, once, by its id: a repeated handover, a second wake or a restart
// adds nothing. A request another computer is working on is left to it. A request the Business no longer lists (closed by
// any session or computer) is forgotten and its queued pass dropped. The queue holds ids and times only, never the words.
export function queueRequests(handover, events) {
 const listed = list(handover.requests).filter(row => requestId.test(row?.id ?? '') && typeof row.asked_at === 'string'
  && !(row.state === 'working' && row.taken_by_this_computer === false));
 const open = new Set(listed.map(row => row.id));
 const before = events.requests ?? {};
 const requests = Object.fromEntries(Object.entries(before).filter(([id]) => open.has(id)));
 const pending = events.pending.filter(row => row.reason !== 'owner_request' || open.has(row.id));
 for (const { id, asked_at } of listed) {
  if (Object.hasOwn(requests, id)) continue;
  requests[id] = asked_at;
  pending.push({ reason: 'owner_request', id, at: asked_at });
 }
 const same = pending.length === events.pending.length && pending.every((row, index) => row === events.pending[index])
  && Object.keys(requests).length === Object.keys(before).length;
 return same ? events : { ...events, requests, pending };
}

// A publisher answers a held release with a `<!-- release-answer {...} -->` line in the record's manager-jobs.md. Each answer
// whose release is held at its revision in passes/release-dispositions.json queues one pass, once: its identity (release,
// revision, prerequisite, receipt) stays in seen, so a repeated read, a repeated line or a restart adds nothing.
export function queueReleaseAnswers(intake, holds, events) {
 const seen = { ...events.seen }, releases = new Set();
 for (const [, text] of intake.matchAll(/^<!-- release-answer (\{[^\r\n]+\}) -->\r?$/gm)) {
  let answer;
  try { answer = JSON.parse(text); } catch { continue; }
  const { release, revision, prerequisite, receipt } = answer ?? {};
  const hold = typeof release === 'string' && Object.hasOwn(holds, release) ? holds[release] : null;
  if (typeof hold?.retry_at !== 'string' || hold.commit !== revision || typeof prerequisite !== 'string' || typeof receipt !== 'string') continue;
  const id = 'release_answer:' + fingerprint([release, revision, prerequisite, receipt.trim()]);
  if (Object.hasOwn(seen, id)) continue;
  seen[id] = Date.now();
  releases.add(release);
 }
 return releases.size
  ? { ...events, seen, pending: [...events.pending, { reason: 'release_answer', releases: [...releases], at: new Date().toISOString() }] }
  : events;
}

// The manager asks for a newer rer in work/rer-update; rer_update.py installs it outside the seal. Only the installed
// version, which no sealed pass can write, wakes a pass.
export function queueRerVersion(version, events) {
 if (!version || events.rer === version) return events;
 const pending = events.rer === undefined ? events.pending
  : [...events.pending, { reason: 'rer_updated', version, at: new Date().toISOString() }];
 return { ...events, rer: version, pending };
}

// Whether a session already decided on the release a row lists: passes/release-dispositions.json holds it at this revision
// (release_state.py names the key), finished or held. The catalogue can list a release long after that. release-watch.py
// wakes the manager when a hold's time comes, and queueReleaseAnswers above when its publisher answers it.
function decided({ listing, repository, version, source_revision }, dispositions) {
 const name = /^https:\/\/github\.com\/([\w.-]+\/[\w.-]+)$/.exec(repository ?? '')?.[1].toLowerCase();
 return dispositions[`${listing}:${name}:v${version}`]?.commit === source_revision;
}
// Only a plain step up counts: a catalogue that goes back to an earlier version lists one that is no longer installed.
function newer(version, before) {
 const [a, b] = [version, before].map(value => /^(\d+)\.(\d+)\.(\d+)$/.exec(value)?.slice(1).map(Number));
 const at = a && b ? a.findIndex((part, index) => part !== b[index]) : -1;
 return at >= 0 && a[at] > b[at];
}

// What is due for the company's manager: a session when something changed (reasons lists each change once; an unchanged
// input never wakes again), or when the time the manager chose for its next session has come (nextWakeAt, main.mjs). A
// company new to this loop, or a snapshot on it with no chosen time, has one due at once. `alerts` is what fails (alerts.mjs).
export function nextWork(handover, alerts, previous, now = Date.now(), releasePending = false, immediateReleases = false,
 dispositions = {}) {
 const wake = [...new Set(list(handover.wake)
  .filter(entry => typeof entry?.reason === 'string' && !eventKinds.has(entry.reason) && entry.reason.length <= 500 && typeof entry.at === 'string'
   && Number.isFinite(Date.parse(entry.at)) && Date.parse(entry.at) <= now)
  .sort((a, b) => Date.parse(b.at) - Date.parse(a.at))
  .slice(0, 256)
  .map(entry => fingerprint([entry.reason, Date.parse(entry.at)])))];
 const access = fingerprint(list(handover.hand_off).map(row => [row.grant_id, row.state]).sort());
 const wanted = list(handover.wanted);
 const published = wanted.filter(row => row?.listing && row.version && row.source_revision);
 const releases = fingerprint(published.map(row => [row.listing, row.version, row.source_revision]).sort());
 // Beside the digest, each listed release by its tool, so a change names its tool. A snapshot without it cannot tell.
 const listed = Object.fromEntries(published.map(row => [row.listing, [row.version, row.source_revision]]));
 const undecided = published.some(row => {
  const [version, revision] = previous?.listed?.[row.listing] ?? [];
  if (version === row.version && revision === row.source_revision) return false;
  return !(newer(row.version, version) && decided(row, dispositions));
 });
 // Keep the installed digest comparable across upgrades. A proposal can also change wanted without a new_work signal.
 // Bind each outside choice to its own purpose and predecessor, even when two projects trade places.
 const choices = fingerprint(wanted.map(({ listing, reason, replaces }) => fingerprint([listing, reason, replaces])).sort());
 const outsideChoices = fingerprint(wanted.filter(row => !row.listing)
  .map(({ words, source_url, keep, reason, replaces }) => fingerprint([words, source_url, keep, reason, replaces])).sort());
 // The owner can edit just the workflow or confirm a suggested source on a saved choice.
 const moves = fingerprint(wanted.filter(row => row.owner_workflow || row.replaces_from === 'owner')
  .map(({ listing, words, owner_workflow, replaces_from }) => fingerprint([listing, words, owner_workflow, replaces_from])).sort());
 // A plain catalogue needs no extra fields. Keep already saved empty pairs stable too.
 const details = outsideChoices !== empty || moves !== empty || (previous?.outsideChoices === empty && previous.moves === empty)
  ? { outsideChoices, moves } : {};
 // The standing direction is the owner's own words to the manager: a new revision is read at once.
 const direction = fingerprint(handover.standing_direction ?? null);
 const current = previous?.loop === loop;
 const chosenAt = current && typeof previous.nextWakeAt === 'string' ? Date.parse(previous.nextWakeAt) : NaN;
 const nextAt = Number.isFinite(chosenAt) ? chosenAt : now;
 const reasons = [];
 if (!previous) reasons.push('First connection');
 if (previous?.paused) reasons.push('Business resumed');
 const handled = new Set(list(previous?.wake));
 if (wake.some(key => !handled.has(key))) reasons.push('New work in the Business handover');
 if (previous && access !== previous.access) reasons.push('Business access changed');
 // A sparse catalogue checkpoint means no owner details, including after restart. With outside
 // choices a legacy checkpoint lacks their identity, so learn missing digests on the first read.
 const priorMoves = previous?.moves ?? (previous?.choices && outsideChoices === empty ? empty : undefined);
 if ((previous?.choices && choices !== previous.choices) || (previous?.outsideChoices && outsideChoices !== previous.outsideChoices)
  || (priorMoves && moves !== priorMoves))
  reasons.push('The Business’s tool choices changed');
 if (previous?.direction !== undefined && direction !== previous.direction) reasons.push('The owner’s standing direction changed: read standing_direction in read_handover and follow it from now');
 if (immediateReleases && previous && releases !== previous.releases && undecided && !releasePending) reasons.push(catalogueRelease);
 reasons.push(...alertReasons(list(alerts), previous?.alerts, now));
 if (previous && !current) reasons.push(firstReason);
 else if (previous && !Number.isFinite(chosenAt)) reasons.push(unsetReason);
 else if (previous && now >= nextAt) reasons.push(chosenReason);
 return { reasons, early: nextAt > now, next: { loop, wake, access, releases, listed, choices, ...details, direction,
  // What the last session that worked was told; a session that starts is told the rest (main.mjs).
  alerts: list(previous?.alerts),
  // Only a session that succeeds moves it, to the time it chose (main.mjs).
  nextWakeAt: new Date(nextAt).toISOString(), paused: false } };
}
