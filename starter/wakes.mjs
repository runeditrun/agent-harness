import { createHash } from 'node:crypto';

const day = 24 * 3600_000;
const fingerprint = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');
const list = value => Array.isArray(value) ? value : [];
const eventKinds = new Set(['new_work', 'owner_answer', 'release']);
// A tool door the starter cannot read for a reason the company manager fixes, and the wake reason it gives.
const closedStates = {
 seed_token_unavailable: 'A chosen tool’s agent door is not paired, so its events cannot wake its specialist',
 door_refused: 'A paired tool’s agent door refuses the company’s access, so its events cannot wake its specialist',
};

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

export function nextWork(handover, health, previous, now = Date.now(), releasePending = false, doors = {}) {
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
 // Once per tool and state: a door still closed the same way on later polls does not wake again (the daily pass retries it).
 const closed = Object.keys(doors).filter(app => closedStates[doors[app]]).map(app => `${app}:${doors[app]}`);
 const newlyClosed = closed.filter(door => !list(previous?.closedDoors).includes(door));
 for (const [state, words] of Object.entries(closedStates)) {
  const apps = newlyClosed.filter(door => door.endsWith(':' + state)).map(door => door.slice(0, -state.length - 1));
  if (previous && apps.length) reasons.push(`${words}: ${apps.join(', ')}`);
 }
 if (daily && previous) reasons.push('Daily management pass');
 return { reasons, next: { wake, access, releases, intent, health,
  closedDoors: [...new Set([...list(previous?.closedDoors), ...closed])].filter(door => doors[door.split(':')[0]] !== 'readable').sort(),
  dailyAt: daily ? now : previous.dailyAt, paused: false } };
}
