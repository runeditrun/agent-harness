import { createHash } from 'node:crypto';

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
// A tool door the starter cannot read for a reason the company manager fixes, and the wake reason it gives.
const closedStates = {
 seed_token_unavailable: 'A chosen tool’s agent door is not paired, so its events cannot wake its specialist',
 door_refused: 'A paired tool’s agent door refuses the company’s access, so its events cannot wake its specialist',
};
const requestId = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

function queueWake(events, reason, at, cursor = reason) {
 if (typeof at !== 'string') return events;
 const time = Date.parse(at);
 if (!Number.isFinite(time) || new Date(time).toISOString() !== at || time <= (events.seen[cursor] ?? -Infinity)) return events;
 const pending = events.pending.some(row => row.reason === reason && row.at === at)
  ? events.pending : [...events.pending, { reason, at }];
 return { ...events, seen: { ...events.seen, [cursor]: time }, pending };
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
  updated = queueWake(updated, row.reason, row.at);
 }
 if (!independent) return updated;
 // An offline starter can still see pre-upgrade work, using the same checkpoint as an old handover.
 updated = queueWake(updated, 'new_work', handover.legacy_new_work_at);
 // The legacy checkpoint can be newer than an independent signal.
 return queueWake(updated, 'new_work', handover.independent_new_work_at, 'independent_new_work');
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

// What this starter has seen of each tool address: its current health and when it first observed it (ISO UTC). A
// later probe with the same result keeps the first observation; a changed result starts a new one. Only actual probe
// results are recorded, so a wake never states an onset earlier than the starter saw.
export function observeHealth(seen, health, at) {
 return Object.fromEntries(Object.entries(health).map(([address, healthy]) =>
  [address, seen[address]?.healthy === healthy ? seen[address] : { healthy, at }]));
}

// What is due for the company's manager: a session when something changed (reasons lists each change once; an unchanged
// input never wakes again), or when the time the manager chose for its next session has come (nextWakeAt, main.mjs). A
// company new to this loop, or a snapshot on it with no chosen time, has one due at once.
export function nextWork(handover, health, previous, now = Date.now(), releasePending = false, doors = {}, immediateReleases = false,
 healthSeen = {}) {
 const wake = [...new Set(list(handover.wake)
  .filter(entry => typeof entry?.reason === 'string' && !eventKinds.has(entry.reason) && entry.reason.length <= 500 && typeof entry.at === 'string'
   && Number.isFinite(Date.parse(entry.at)) && Date.parse(entry.at) <= now)
  .sort((a, b) => Date.parse(b.at) - Date.parse(a.at))
  .slice(0, 256)
  .map(entry => fingerprint([entry.reason, Date.parse(entry.at)])))];
 const access = fingerprint(list(handover.hand_off).map(row => [row.grant_id, row.state]).sort());
 const wanted = list(handover.wanted);
 const releases = fingerprint(wanted.filter(row => row?.listing && row.version && row.source_revision)
  .map(row => [row.listing, row.version, row.source_revision]).sort());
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
 const changedHealth = Object.keys(health).filter(address =>
  previous?.health?.[address] === undefined ? !health[address] : previous.health[address] !== health[address]);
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
 if (immediateReleases && previous && releases !== previous.releases && !releasePending) reasons.push(catalogueRelease);
 // Each changed tool by hostname only, with its result and when the starter first saw it.
 const results = changedHealth.map(address => {
  const since = healthSeen[address]?.healthy === health[address] ? `, seen since ${healthSeen[address].at}` : '';
  return `${new URL(address).hostname} (${health[address] ? 'recovered' : 'failed'}${since})`;
 });
 if (changedHealth.length) reasons.push('Tool health changed at ' + [...new Set(results)].join(', '));
 // Once per tool and state: a door still closed the same way on later polls does not wake again (the daily session retries it).
 const closed = Object.keys(doors).filter(app => closedStates[doors[app]]).map(app => `${app}:${doors[app]}`);
 const newlyClosed = closed.filter(door => !list(previous?.closedDoors).includes(door));
 for (const [state, words] of Object.entries(closedStates)) {
  const apps = newlyClosed.filter(door => door.endsWith(':' + state)).map(door => door.slice(0, -state.length - 1));
  if (previous && apps.length) reasons.push(`${words}: ${apps.join(', ')}`);
 }
 if (previous && !current) reasons.push(firstReason);
 else if (previous && !Number.isFinite(chosenAt)) reasons.push(unsetReason);
 else if (previous && now >= nextAt) reasons.push(chosenReason);
 return { reasons, next: { loop, wake, access, releases, choices, ...details, direction, health,
  closedDoors: [...new Set([...list(previous?.closedDoors), ...closed])].filter(door => doors[door.split(':')[0]] !== 'readable').sort(),
  // Only a session that succeeds moves it, to the time it chose (main.mjs).
  nextWakeAt: new Date(nextAt).toISOString(), paused: false } };
}
