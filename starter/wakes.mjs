import { createHash } from 'node:crypto';

const day = 24 * 3600_000;
const fingerprint = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');
const list = value => Array.isArray(value) ? value : [];
const eventKinds = new Set(['new_work', 'owner_answer', 'release']);
const askWakeMs = 5_000;
const requestId = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

export function queueWakes(handover, events) {
 let updated = events;
 for (const row of list(handover.wake)) {
  if (!eventKinds.has(row?.reason) || typeof row.at !== 'string') continue;
  const time = Date.parse(row.at);
  if (!Number.isFinite(time) || new Date(time).toISOString() !== row.at) continue;
  const { reason, at } = row;
  // The Business retains the latest timestamp for each reason. A read never acknowledges it.
  if (time <= (updated.seen[reason] ?? -Infinity)) continue;
  updated = {
   ...updated,
   seen: { ...updated.seen, [reason]: time },
   pending: [...updated.pending, { reason, at }],
  };
 }
 return updated;
}

// Each open request the Business lists queues one pass, once, by its id: a repeated handover, a second wake or a restart
// adds nothing. A request another computer is working on is left to it. A request the Business no longer lists (closed by
// any session or computer) is forgotten and its queued pass dropped. The queue holds ids and times only, never the words.
// The Business writes a new_work wake in the same batch as each ask (requests/store.ts askRequest: the wake's time is the
// ask's, give or take its own write): that wake is the request's own, so it starts no second, generic pass. A new_work
// at any other time is other new work and stays queued.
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
 const asks = listed.map(row => Date.parse(row.asked_at));
 const ownWake = row => row.reason === 'new_work' && asks.some(at => Date.parse(row.at) - at >= -askWakeMs && Date.parse(row.at) - at <= askWakeMs);
 for (let index = pending.length - 1; index >= 0; index--) if (ownWake(pending[index])) pending.splice(index, 1);
 const same = pending.length === events.pending.length && pending.every((row, index) => row === events.pending[index])
  && Object.keys(requests).length === Object.keys(before).length;
 return same ? events : { ...events, requests, pending };
}

export function nextWork(handover, health, previous, now = Date.now(), releasePending = false) {
 const wake = [...new Set(list(handover.wake)
  .filter(entry => typeof entry?.reason === 'string' && !eventKinds.has(entry.reason) && entry.reason.length <= 500 && typeof entry.at === 'string'
   && Number.isFinite(Date.parse(entry.at)) && Date.parse(entry.at) <= now)
  .sort((a, b) => Date.parse(b.at) - Date.parse(a.at))
  .slice(0, 256)
  .map(entry => fingerprint([entry.reason, Date.parse(entry.at)])))];
 const access = fingerprint(list(handover.hand_off).map(row => [row.grant_id, row.state]).sort());
 const releases = fingerprint(list(handover.wanted).filter(row => row?.listing && row.version && row.source_revision)
  .map(row => [row.listing, row.version, row.source_revision]).sort());
 const intent = fingerprint(list(handover.wanted).map(({ version, source_revision, ...wanted }) => wanted));
 const changedHealth = Object.keys(health).filter(address =>
  previous?.health?.[address] === undefined ? !health[address] : previous.health[address] !== health[address]);
 // A seeded or older snapshot without dailyAt is due at once.
 const daily = !previous || !(now - previous.dailyAt < day);
 const reasons = [];
 if (!previous) reasons.push('First connection');
 if (previous?.paused) reasons.push('Business resumed');
 const handled = new Set(list(previous?.wake));
 if (wake.some(key => !handled.has(key))) reasons.push('New work in the Business handover');
 if (previous && access !== previous.access) reasons.push('Business access changed');
 if (previous && intent !== previous.intent) reasons.push('The Business’s tool choices changed');
 if (previous && releases !== previous.releases && !releasePending) reasons.push('A tool’s published release changed');
 if (changedHealth.length) reasons.push('Tool health changed at ' + [...new Set(changedHealth.map(url => new URL(url).hostname))].join(', '));
 if (daily && previous) reasons.push('Daily management pass');
 return { reasons, next: { wake, access, releases, intent, health, dailyAt: daily ? now : previous.dailyAt, paused: false } };
}
