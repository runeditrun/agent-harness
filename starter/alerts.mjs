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
const doorId = 'door:';
export const isDoor = ({ id }) => id.startsWith(doorId);

// events.alerts: [{ id, state, since, until }]. `since` is when the starter first saw it, `until` when it first saw it over. The
// snapshot's `alerts` is this list as the last session that worked was given it, so what differs is news.
// `looked` is what a look found: a state by id, or null where nothing is wrong. What it does not name stays as it was.
export function noteAlerts(events, looked, now = Date.now()) {
 const at = new Date(now).toISOString(), before = events.alerts ?? [];
 const alerts = before.filter(row => !row.until || Date.parse(row.until) > now - keepMs)
  .map(row => row.until || !Object.hasOwn(looked, row.id) || looked[row.id] === row.state ? row : { ...row, until: at });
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
// The health look answers every address it read; an address that is no longer a tool's is over too.
export const healthLook = (events, health) => ({
 ...Object.fromEntries((events.alerts ?? []).filter(({ id }) => id.startsWith('https:')).map(({ id }) => [id, null])),
 ...Object.fromEntries(Object.entries(health).map(([address, healthy]) => [address, healthy ? null : 'failed'])),
});
// `available` is what the last poll of each door said (main.mjs). A door that did not answer at all says nothing about its access.
export const doorLook = available => Object.fromEntries([...available].filter(([, state]) => state === 'readable' || closedStates[state])
 .map(([key, state]) => [doorId + key, state === 'readable' ? null : state]));
export const doorOf = key => doorId + key;

const same = (a, b) => a.id === b.id && a.since === b.since && a.until === b.until;
const news = (alerts, told) => alerts.filter(row => !told.some(old => same(old, row)));
// What has stood for a minute and no session was told.
export const standing = (alerts, told = [], now = Date.now()) =>
 news(alerts, told).filter(row => !row.until && Date.parse(row.since) <= now - secondLookMs);
function flapping(alerts, told, now) {
 const today = alerts.filter(row => row.until && Date.parse(row.until) > now - dayMs), fresh = news(today, told);
 const count = (rows, id) => rows.filter(row => row.id === id).length;
 return [...new Set(fresh.map(({ id }) => id))].filter(id => count(fresh, id) >= often && count(today, id) - count(fresh, id) < often);
}

const name = id => id.startsWith('https:') ? new URL(id).hostname : isDoor({ id }) ? `the agent door of ${id.slice(doorId.length)}` : id;
export function alertReasons(alerts, told = [], now = Date.now()) {
 const stand = standing(alerts, told, now), reasons = [];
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
// What the session about to start is told besides: what was over by itself, and what began less than a minute ago.
export function alertNotes(alerts, told = [], now = Date.now()) {
 const stand = standing(alerts, told, now), groups = Map.groupBy(news(alerts, told).filter(row => !stand.includes(row)), ({ id, state }) => `${name(id)} ${state}`);
 const lines = [...groups].map(([what, rows]) => {
  const last = rows.at(-1), many = rows.length > 1;
  const end = !last.until ? `${many ? `, last ${last.since}` : ''}, a moment ago, and not looked at again yet`
   : last.until === last.since ? '' : `, over by ${last.until}`;
  return `${what}${many ? ` ${rows.length} times, first` : ','} seen ${rows[0].since}${end}`;
 });
 return lines.length ? [`Since the last session, for your information (no session was started for it): ${lines.join(' · ')}`] : [];
}
