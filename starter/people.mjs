// People outside the company: who waits, when that starts a session, and what the session is told.

// Somebody who writes starts a session at once. After such a session, and for every other event, those close together make one: it
// starts once nothing came for two minutes, and at the latest five minutes after the first one read or that session's start.
const quietMs = 2 * 60_000, longestMs = 5 * 60_000;
// A person who wrote waits for an answer now. For a sign-up, a booking or a payment such a session starts at most once an hour,
// the first at once, so an evening on which thirty people sign up is a few sessions. What needs nothing (`note`) starts none:
// it stands in the next session's wake line, and only after a day without one does it start its own.
const pacedMs = 60 * 60_000, noteMs = 24 * 60 * 60_000;
// An event is remembered for thirty days, and an older one never wakes. What waits at the very first read wakes nobody, but for who
// came to a tool that setup left after setup ended (setUpAt); the margin before is for a message on its way in, or a clock that differs.
const rememberMs = 30 * 24 * 60 * 60_000, marginMs = 10 * 60_000;
const speaks = new Set([undefined, 'wrote', 'asked_to_stop']);
const spoke = row => !row.note && speaks.has(row.kind), paced = row => !row.note && !speaks.has(row.kind);

// When setup ended, by the Business's own time, for a tool it left whose people were never read yet. events.firstWatch (main.mjs) has
// `at` and `apps`, the tools there were at the first listing since: without it, every tool known is one setup left. A tool added later has none.
export function setUpAt(events, { app, people }) {
 const { at, apps } = events.firstWatch ?? {};
 return events[people] || apps && !apps.includes(app) ? undefined : at;
}

// events.customers, events.inquiries and events['outside:<tool>'], one for each tool: `since` the first read, `seen` every event by
// id and time, so each wakes once, and `waiting` the ones no session has taken yet. One that is answered leaves by itself. A customer
// who writes again replaces the message that waited on that ticket and keeps its place (`from`), so steady writing cannot put the session off.
// Held mail joined a watch that may already have run: `heldSince` is the first read of that list, and what lay there then wakes nobody.
export function queuePeople(events, { app, people, wrote, reach, unread, aside, installation, feed }) {
 const now = Date.now(), prior = events[people];
 const previous = prior?.installation ?? prior?.waiting.find(row => row.installation)?.installation;
 const before = previous && previous !== installation ? undefined : prior;
 const setUp = setUpAt(events, { app, people }), first = (setUp ?? now) - marginMs;
 const since = before?.since ?? first, oldest = Math.max(since, now - rememberMs);
 const heldSince = before?.heldSince ?? (aside ? before ? now - marginMs : first : undefined);
 const seen = Object.fromEntries(Object.entries(before?.seen ?? {}).filter(([, at]) => at >= oldest));
 const fresh = wrote.filter(({ id, at, held }) => at >= (held ? Math.max(oldest, heldSince) : oldest) && !Object.hasOwn(seen, id));
 for (const { id, at } of fresh) seen[id] = at;
 const waited = before?.waiting ?? [], listed = new Map(wrote.map(row => [row.id, row]));
 const waiting = [];
 for (const row of waited) {
  const current = listed.get(row.id);
  if (current) {
   waiting.push({ ...current, from: row.from });
   continue;
  }
  const beyond = row.at <= reach && !wrote.some(({ ticket }) => ticket === row.ticket);
  // Conversations cannot settle a kept desk wait. The feed cannot settle held mail.
  // Keep their place without waking or riding along until the right list confirms them.
  if (people === 'customers') {
   const unknown = row.held ? feed || unread : beyond || !feed && row.open?.tool === 'happytohelp.outside_desk.read';
   if (unknown && row.at >= oldest) waiting.push({ ...row, unconfirmed: true });
  } else if (beyond) waiting.push(row);
 }
 for (const row of fresh) if (before ? !row.held || before.heldSince !== undefined : row.at >= setUp) waiting.push({ ...row, from: waited.find(({ ticket }) => ticket === row.ticket)?.from ?? row.at });
 return before && installation === before.installation && heldSince === before.heldSince
  && !fresh.length && JSON.stringify(waiting) === JSON.stringify(waited) && Object.keys(seen).length === Object.keys(before.seen).length
  ? events : { ...events, [people]: { installation, since, heldSince, seen, waiting } };
}

const own = { customers: 'happytohelp', inquiries: 'pane' }, prefix = 'outside:';
const places = events => Object.keys(events).flatMap(people => own[people] ? [{ tool: own[people], people }]
 : people.startsWith(prefix) ? [{ tool: people.slice(prefix.length), people }] : []);
// Everyone who waits, or only those in the tools named.
export const peopleWaiting = (events, tools) => places(events).filter(({ tool }) => !tools || tools.has(tool))
 .flatMap(({ tool, people }) => events[people].waiting.filter(row => !row.unconfirmed).map(row => ({ ...row, tool, installation: events[people].installation })));
// The events without the people a session took. `alone` is when it started, if only they woke it: the hour and the five minutes
// above count from there.
export function peopleTaken(events, taken, alone) {
 if (!taken.length) return events;
 const handled = (row, tool, installation) => taken.some(item => item.tool === tool && item.installation === installation && item.id === row.id);
 return { ...events, ...alone && taken.some(paced) && { peopleAt: alone }, ...alone && taken.some(spoke) && { spokeAt: alone },
  ...Object.fromEntries(places(events).map(({ tool, people }) => [people,
   { ...events[people], waiting: events[people].waiting.filter(row => !handled(row, tool, events[people].installation)) }])) };
}
export function peopleDue(waiting, { peopleAt = 0, spokeAt = 0 }) {
 const now = Date.now(), act = waiting.filter(row => !row.note && (!paced(row) || now >= peopleAt + pacedMs));
 return act.some(spoke) && now >= spokeAt + longestMs
  || act.length > 0 && now >= Math.min(Math.max(...act.map(row => row.at)) + quietMs, Math.min(...act.map(row => row.from)) + longestMs)
  || waiting.some(row => row.note && now >= row.at + noteMs);
}

const isTime = value => /^\d{4}-\d\d-\d\dT/.test(value), most = 20;
const names = ids => ids.slice(0, most).join(', ') + (ids.length > most ? ` and ${ids.length - most} more` : '');
const words = kind => kind.replaceAll('_', ' ');
// One line for each tool, kind and read. Reads that differ only in the time they start from are one read, from the earliest.
function outsideWords(rows) {
 const groups = new Map();
 for (const { tool, kind, id, open } of rows) {
  const args = Object.entries(open.args), times = args.filter(([, value]) => isTime(value));
  const key = JSON.stringify([tool, kind, open.tool, args.filter(([, value]) => !isTime(value))]);
  const group = groups.get(key) ?? { tool, kind, read: open.tool, args: { ...open.args }, ids: [] };
  for (const [name, value] of times) if (value < group.args[name]) group.args[name] = value;
  group.ids.push(id);
  groups.set(key, group);
 }
 const all = [...groups.values()];
 return [...all.slice(0, most).map(({ tool, kind, read, args, ids }) => `${ids.length} ${words(kind)} in ${tool} (${read} ${JSON.stringify(args)}): ${names(ids)}`),
  ...all.length > most ? [`${all.slice(most).reduce((sum, { ids }) => sum + ids.length, 0)} more, in the same lists`] : []];
}
function noteWords(rows) {
 const tools = Map.groupBy(rows, row => row.tool);
 return [...tools].map(([tool, all]) => {
  const kinds = [...Map.groupBy(all, row => row.kind)].map(([kind, some]) => `${some.length} ${words(kind)}`).join(', ');
  const since = new Date(Math.min(...all.map(row => row.at))).toISOString();
  return `Already dealt with by ${tool} itself, for you to know: ${kinds} (${all[0].open.tool.split('.')[0]}.outside.list ${JSON.stringify({ since })})`;
 });
}

// Says where each waits and what the tool itself knows of it, never what it is about: only reading it tells a stop from a question.
// `alone` is the time already set for the next session, when people outside are all that woke this one.
export function peopleReason(waiting, alone) {
 const some = (rows, one, many, where, name) => rows.length ? [`${rows.length} ${rows.length === 1 ? one : many} ${where}: ${rows.map(name).join(', ')}`] : [];
 const act = waiting.filter(row => !row.note), older = act.filter(row => !row.kind);
 const help = older.filter(row => row.tool === 'happytohelp'), held = help.filter(row => row.held), site = older.filter(row => row.tool === 'pane');
 const lines = [...some(help.filter(row => !row.held), 'customer message waits', 'customer messages wait', 'for an answer in HappyToHelp', ({ id, ticket }) => `ticket ${ticket} message ${id}`),
  ...some(held, 'mail waits', 'mails wait', 'in HappyToHelp outside the queue, held aside (happytohelp.held_mail.read)', ({ id }) => `held mail ${id}`),
  ...some(site, 'inquiry from the website form waits', 'inquiries from the website form wait', 'in Pane (pane.inquiries.list)', ({ id }) => `inquiry ${id}`),
  ...outsideWords(act.filter(row => row.kind)).map(line => 'People outside wait for you: ' + line)];
 return [...lines, ...act.length ? ['Do this first, and read them all before you answer any: a request to stop, to be deleted or from the press comes before ordinary questions'] : [],
  ...noteWords(waiting.filter(row => row.note)),
  'What you may do has not changed: where sending is off you draft and hold, and in a desk the owner wants only read you write nothing',
  ...alone ? [`You need not do your daily pass now: your next session stays at ${alone} unless you write another time`] : []].join('. ');
}
