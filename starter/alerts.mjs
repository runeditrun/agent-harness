import { literalAddress } from './health.mjs';

// What fails, and may mend by itself: a tool's address that does not answer, an agent door the starter cannot read, an alert in a
// tool the starter watches. A failure starts a session only if it still stands a minute after it was first seen, when the starter
// looks again just before that session. One that was over by then starts none, nor does a recovery: the next session is told.
// A minute, because the companies' logs of 10 to 23 Dec 2026 show blips of 5 to 21 seconds, one of at most 50, and the shortest
// real outage took two minutes.
export const secondLookMs = 60_000;
// One tool's failures that were each over by the next look start a session together at the third within a day, once a day.
const often = 3, dayMs = 24 * 60 * 60_000;
// Longer than the longest wait for a session.
const keepMs = 8 * dayMs;

// A door the starter cannot read for a reason the company manager fixes, and the wake reason it gives.
export const closedStates = {
 seed_token_unavailable: 'A chosen tool’s agent door is not paired, so its events wake nobody',
 door_refused: 'A paired tool’s agent door refuses the company’s access, so its events wake nobody',
};
// No names found can mean either local trouble or a lost domain. Give it two ordinary five-minute intervals before asking
// the manager to investigate. Only another health check can establish that the problem lasted that long.
const unknownMs = 10 * 60_000;
const unseen = 'tool-hostnames';
const isTool = ({ id }) => id.startsWith('https:');
const needsLookup = row => isTool(row) && !literalAddress(new URL(row.id));
const doorId = 'door:';
export const isDoor = ({ id }) => id.startsWith(doorId);

// `since` is when the starter first saw the problem, `until` when it first saw it was over. For missing names,
// `recheckedAt` records the first check that warrants investigation. The snapshot keeps what the last successful session saw.
// `looked` is what a look found: a state by id, or null where nothing is wrong. What it does not name stays as it was.
export function noteAlerts(events, looked, now = Date.now()) {
 const at = new Date(now).toISOString(), before = events.alerts ?? [];
 const alerts = before.filter(row => !row.until || Date.parse(row.until) > now - keepMs)
  .map(row => {
   if (row.until || !Object.hasOwn(looked, row.id)) return row;
   if (looked[row.id] !== row.state) return { ...row, until: at };
   // Record this once. A session told of the first miss has not yet heard that it persisted.
   if (row.id === unseen && !row.recheckedAt && now - Date.parse(row.since) >= unknownMs) return { ...row, recheckedAt: at };
   return row;
  });
 for (const [id, state] of Object.entries(looked)) {
  if (state && !alerts.some(row => row.id === id && !row.until)) alerts.push({ id, state, since: at });
 }
 return alerts.length === before.length && alerts.every((row, index) => row === before[index]) ? events : { ...events, alerts };
}
// What a snapshot from before this list says a session was told.
export const toldBefore = ({ health = {}, closedDoors = [] }, since = new Date(Date.now()).toISOString()) => [
 ...Object.keys(health).filter(address => !health[address]).map(id => ({ id, state: 'failed', since })),
 ...closedDoors.map(door => ({ id: doorId + door.slice(0, door.lastIndexOf(':')), state: door.slice(door.lastIndexOf(':') + 1), since })),
];
// The health look names every address it could judge; an address that is no longer a tool's is over too.
export const healthLook = (events, health) => ({
 ...Object.fromEntries((events.alerts ?? []).filter(row => isTool(row) && health[row.id] !== null).map(({ id }) => [id, null])),
 ...Object.fromEntries(Object.entries(health).filter(([, healthy]) => healthy !== null).map(([address, healthy]) => [address, healthy ? null : 'failed'])),
 [unseen]: Object.values(health).includes(null) ? 'unknown' : null,
});
// `available` is what the last poll of each door said (main.mjs). A door that did not answer at all says nothing about its access.
export const doorLook = available => Object.fromEntries([...available].filter(([, state]) => state === 'readable' || closedStates[state])
 .map(([key, state]) => [doorId + key, state === 'readable' ? null : state]));
export const doorOf = key => doorId + key;

const same = (a, b) => a.id === b.id && a.since === b.since && a.until === b.until && a.recheckedAt === b.recheckedAt;
const news = (alerts, told) => alerts.filter(row => !told.some(old => same(old, row)));
// Leave an unconfirmed failure for when names return. Tools reached by IP address are still observable.
export function acknowledgedAlerts(alerts, told = []) {
 if (!alerts.some(row => row.id === unseen && !row.until)) return alerts;
 return alerts.filter(row => row.until || !needsLookup(row) || told.some(old => same(old, row)));
}
export function standing(alerts, told = [], now = Date.now()) {
 return news(acknowledgedAlerts(alerts, told), told).filter(row => !row.until && (row.id === unseen
  ? row.recheckedAt : Date.parse(row.since) <= now - secondLookMs));
}
function flapping(alerts, told, now) {
 const today = alerts.filter(row => row.until && Date.parse(row.until) > now - dayMs && row.id !== unseen), fresh = news(today, told);
 const count = (rows, id) => rows.filter(row => row.id === id).length;
 return [...new Set(fresh.map(({ id }) => id))].filter(id => count(fresh, id) >= often && count(today, id) - count(fresh, id) < often);
}

const name = id => isTool({ id }) ? new URL(id).hostname : isDoor({ id }) ? `the agent door of ${id.slice(doorId.length)}` : id;
export function alertReasons(alerts, told = [], now = Date.now()) {
 const stand = standing(alerts, told, now), reasons = [];
 const missing = stand.find(row => row.id === unseen);
 if (missing) reasons.push(`This computer found no public address for any tool hostname at ${missing.since} and again at ${missing.recheckedAt}. Health for those tools is unknown. Check for a local DNS or proxy problem or a lost domain before reporting an outage`);
 const failed = stand.filter(row => row.state === 'failed').map(({ id, since }) => `${name(id)} (failed, seen since ${since})`);
 if (failed.length) reasons.push('Tool health changed at ' + [...new Set(failed)].join(', '));
 for (const [state, words] of Object.entries(closedStates)) {
  const doors = stand.filter(row => row.state === state).map(({ id }) => id.slice(doorId.length));
  if (doors.length) reasons.push(`${words}: ${doors.join(', ')}`);
 }
 const often = flapping(alerts, told, now).map(name);
 if (often.length) reasons.push(`Fails again and again, and each time it was over by the next look: ${often.join(', ')}`);
 return reasons;
}
// What the session about to start is told besides: what was over by itself, what began less than a minute ago, and what this
// computer cannot see.
export function alertNotes(alerts, told = [], now = Date.now()) {
 const stand = standing(alerts, told, now), fresh = news(alerts, told).filter(row => !stand.includes(row));
 const groups = Map.groupBy(fresh.filter(row => row.id !== unseen), ({ id, state }) => `${name(id)} ${state}`);
 const lines = [...groups].map(([what, rows]) => {
  const last = rows.at(-1), many = rows.length > 1;
  const end = !last.until ? `${many ? `, last ${last.since}` : ''}, a moment ago, and not looked at again yet`
   : last.until === last.since ? '' : `, over by ${last.until}`;
  return `${what}${many ? ` ${rows.length} times, first` : ','} seen ${rows[0].since}${end}`;
 });
 const notes = lines.length ? [`Since the last session, for your information (no session was started for it): ${lines.join(' · ')}`] : [];
 const gaps = fresh.filter(row => row.id === unseen), last = gaps.at(-1);
 if (last) {
  const when = gaps.length > 1 ? `${gaps.length} times since ${gaps[0].since}, last at ${last.since}` : `at ${last.since}`;
  notes.push(`This computer found no public address for any tool hostname ${when}, so their health was unknown` +
   (last.until ? `. That gap ended by ${last.until}` : ''));
 }
 return notes;
}
