import { createHash } from 'node:crypto';

export const toolPollMs = 60_000;
// Longer than a long weekend: an outage that began while the owner's laptop was shut still wakes the manager when it opens.
// Each event is remembered a little longer than that, so one at the edge is not forgotten between a poll and its saving.
const lookbackMs = 7 * 24 * 60 * 60_000, rememberEventMs = lookbackMs + 10 * 60_000;
// What was already open more than a day before the first look wakes nobody.
const firstLookMs = 24 * 60 * 60_000;
const nativeId = /^[\w.:-]{1,200}$/;
const doors = {
 uptime: { scope: 'uptime:read', seat: 'status editor', read: uptimeIncidents },
 oncall: { scope: 'incidents:read', seat: 'on-call responder', read: oncallWatch },
 spool: { scope: 'spool:evidence', seat: 'triage engineer', read: spoolIssues },
 // The manager's own: a person outside wrote. `people` names where starter-events.json keeps them. These lists read far more
 // of the tool's database than the ones above (some twelve rows for every ticket the help desk holds), so they are asked less often.
 happytohelp: { scope: 'happytohelp.conversations.list', every: 3 * 60_000, read: customerMessages, people: 'customers' },
 pane: { scope: 'pane:inquiries.read', every: 3 * 60_000, read: websiteInquiries, people: 'inquiries' },
};
// Spool's catalogue listing is errors-workbench; a company's row names the listing it chose.
const listings = { uptime: 'uptime', oncall: 'oncall', spool: 'spool', 'errors-workbench': 'spool', happytohelp: 'happytohelp', pane: 'pane' };

// The watched tools are the company's own rows in installations.list: no file to write and no restart when a tool is
// paired later. A row whose door is not paired yet answers a refusal and waits for the next poll.
export function toolSources(apps) {
 const seen = new Set();
 return (Array.isArray(apps) ? apps : []).flatMap(row => {
  const door = doors[listings[row?.app]];
  if (!door || seen.has(row.app) || typeof row.address !== 'string') return [];
  try { if (new URL(row.address).protocol !== 'https:') return []; } catch { return []; }
  seen.add(row.app);
  return [{ app: row.app, tool: listings[row.app], ...door }];
 });
}

const ms = value => typeof value === 'string' ? Date.parse(value) : Number.isFinite(value) && value < 1e12 ? value * 1000 : value;

async function uptimeIncidents(call) {
 const { items } = await call('uptime.monitors.list', {});
 const rows = [];
 for (const monitor of items) {
  if (!monitor.enabled || !['Failing', 'Recovering'].includes(monitor.current?.state)) continue;
  const { incidents } = await call('uptime.reports.read', { id: monitor.id, period: '24h' });
  for (const incident of incidents) {
   if (!incident.imported && incident.endedAt === null) rows.push({ kind: 'check_down', id: incident.id, subject: monitor.id, at: ms(incident.startedAt) });
  }
 }
 return rows;
}

// An active alert wakes the on-call responder.
async function oncallAlerts(call) {
 const rows = [];
 let cursor;
 do {
  const { data } = await call('oncall.alerts.list', { state: 'active', limit: 100, ...(cursor && { cursor }) });
  for (const alert of data.alerts) {
   const trigger = alert.observations.find(row => row.intent === 'trigger');
   if (trigger) rows.push({ kind: 'alert_raised', id: alert.id, subject: alert.id, at: Date.parse(trigger.acceptedAt) });
  }
  if (data.nextCursor && data.nextCursor === cursor) throw Error('Alert pages did not advance.');
  cursor = data.nextCursor;
 } while (cursor);
 return rows;
}

// An alert, an incident nobody acknowledged and an open incident whose source recovered each wake the on-call responder.
async function oncallWatch(call) {
 return [...await oncallAlerts(call), ...await oncallIncidents(call)];
}

// An incident wakes its responder when it opens (nobody has acknowledged it) and again when its source recovers while it
// is still open, so the responder resolves it with the evidence or says why it stays open.
async function oncallIncidents(call) {
 const { data } = await call('oncall.incidents.list', {});
 return data.flatMap(incident => {
  if (incident.state === 'resolved') return [];
  const rows = [];
  if (incident.state === 'declared') rows.push({ kind: 'incident_opened', id: incident.id, subject: incident.service, at: ms(incident.createdAt) });
  if (incident.sourceRecovery?.at) rows.push({ kind: 'incident_source_recovered', id: incident.id, subject: incident.service, at: ms(incident.sourceRecovery.at) });
  return rows;
 });
}

// A new open issue, or a regression of a resolved one, wakes the triage engineer.
async function spoolIssues(call) {
 const { items: projects } = await call('spool.projects.list', {});
 const rows = [];
 for (const project of projects) {
  const { items } = await call('spool.issues.list', { project: project.id });
  for (const issue of items) {
   if (issue.state !== 'open') continue;
   if (issue.attention?.kind === 'regression') rows.push({ kind: 'issue_regressed', id: issue.id, subject: project.id, at: ms(issue.attention.created) });
   else rows.push({ kind: 'issue_new', id: issue.id, subject: project.id, at: ms(issue.first_seen) });
  }
 }
 return rows;
}

// Every New or Open ticket whose latest public message is a customer's and unanswered. HappyToHelp leaves out automatic and
// imported mail, and makes no ticket of spam. Ids and times only: a customer's words, name and address stay in HappyToHelp.
// The ticket updated last comes first and a new message updates its ticket, so the first page holds every new one. `reach` is
// how far back a full page looks: a message from after it that the page does not list is answered.
async function customerMessages(call, open) {
 const { conversations, next_cursor, held_mail } = await call('happytohelp.conversations.list', { needs_reply: true });
 const rows = conversations.map(row => ({ id: row.needs_reply_message_id, ticket: row.id, at: row.waiting_since }));
 // The held list has a scope of its own. Where it is refused the tickets still count, and the receipt says why it was not read.
 let held = [], unread;
 if (held_mail?.held) try { held = await heldMail(await open('happytohelp.held_mail.list')); } catch (error) { unread = error.reason ?? 'held_mail:shape'; }
 return { wrote: [...rows, ...held], unread, reach: next_cursor ? conversations.at(-1).updated_at : -Infinity };
}

// Mail HappyToHelp holds aside makes no ticket and is deleted when it expires. A person's is among it where nothing proved the
// sender, as with mail forwarded from the company's old mailbox. What its rules call spam, a machine's or abuse wakes nobody.
const nobodyWaits = new Set(['spam', 'blocked_sender', 'mail_loop', 'unusable_from', 'requester_cap', 'content_abuse']);
async function heldMail(call) {
 const rows = [];
 let cursor;
 do {
  const { mail, next_cursor } = await call('happytohelp.held_mail.list', cursor ? { cursor } : {});
  for (const { id, reason, received_at } of mail) if (!nobodyWaits.has(reason)) rows.push({ id, ticket: id, at: received_at, held: true });
  if (next_cursor && next_cursor === cursor) throw Error('Held mail pages did not advance.');
  cursor = next_cursor;
 } while (cursor);
 return rows;
}

// Every inquiry from the website's form that is still new, without an answer and not brought in from an earlier website, newest
// first. Pane keeps what its form refused as spam out of this list. An inquiry is listed up to two minutes after it was sent.
// One look reads some four database rows for every inquiry Pane holds, old imported ones too, and Cloudflare's free plan allows
// five million a day. So above a thousand it is asked less often, at most every fifteen minutes.
async function websiteInquiries(call) {
 const { items, next, total } = await call('pane.inquiries.list', { limit: 50 });
 return { wrote: items.filter(({ status, imported, answers }) => status === 'new' && !imported && !answers.length)
  .map(({ id, created_at }) => ({ id, ticket: id, at: Date.parse(created_at) })),
  reach: next ? Date.parse(items.at(-1).created_at) : -Infinity, every: 3 * 60_000 * Math.min(5, Math.max(1, total / 1000)) };
}

// A failed read carries a short reason for the watch receipt: where it stopped and the refusal code, never a message or payload.
// `code` is the Business or door refusal the starter acts on (seed_token_unavailable, door_refused). `reading` is which of
// four the failure is, from the answer itself: the Business's own refusal says it, and a door that turns the bearer away
// (HTTP 401 or 403) is access denied; a failure that says nothing is the service erroring or timing out.
const failed = (reason, cause, code = cause?.code, reading = cause?.reading) => Object.assign(Error('The tool watch could not read its paired door.'),
 { reason, code, reading, ended: cause?.ended });

// A door's short bearer is kept per tool and scope set: the watch asks one scope, the scoreboard every scope the door declares.
const scopesOf = source => source.scopes ?? [source.scope];
const held = source => `${source.app} ${scopesOf(source).join(' ')}`;

async function access(source, business, cache, signal) {
 const key = held(source), kept = cache.get(key);
 if (kept && kept.until > Date.now()) return Object.assign(kept, { kept: true });
 cache.delete(key);
 const granted = await business('app.access', ['--args', JSON.stringify({ seed: source.app, scopes: scopesOf(source) })], signal)
  .catch(error => { throw failed(signal.aborted ? 'timeout' : `access:${error.code ?? 'refused'}`, error); });
 let resource;
 try { resource = new URL(granted?.resource); } catch { throw failed('access:invalid'); }
 if (granted.seed !== source.app || resource.protocol !== 'https:' || resource.port || resource.pathname !== '/mcp' ||
     !nativeId.test(granted.installation_id ?? '') || !granted.access_token) throw failed('access:invalid');
 // Keep a bearer for its life (a day where the tool admits it) less a poll, so a door is not asked for one every minute.
 const life = Number.isSafeInteger(granted.expires_in) ? granted.expires_in * 1000 : 0;
 const entry = { url: resource.href, origin: resource.origin, installation_id: granted.installation_id, token: granted.access_token,
  until: Date.now() + life - toolPollMs };
 if (life > toolPollMs) cache.set(key, entry);
 return entry;
}

// One paired door, opened with the company's own short bearer: rpc(method, params) answers a JSON-RPC result and
// call(name, args) a tool's structured content.
export async function openDoor(source, business, cache, signal) {
 let door = await access(source, business, cache, signal);
 const rpc = async (method, params, name = method) => {
  // The seed doors are stateless MCP. A redirect must never receive the bearer.
  const send = () => fetch(door.url, {
   method: 'POST', redirect: 'error', signal,
   headers: { Authorization: `Bearer ${door.token}`, 'Content-Type': 'application/json',
    Accept: 'application/json, text/event-stream', Origin: door.origin, 'MCP-Protocol-Version': '2025-11-25' },
   body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params }),
  }).catch(() => { throw failed(signal.aborted ? 'timeout' : `${name}:network`); });
  let response = await send();
  // A door that takes a renewed policy ends every bearer issued before it, and the Business dates the next one to work at
  // once. So a bearer the door has already taken is replaced and the call sent once more; a fresh one refused is a refusal.
  if (response.status === 401 && door.kept) {
   cache.delete(held(source));
   door = await access(source, business, cache, signal);
   response = await send();
  }
  if (response.ok) door.kept = true;
  else {
   cache.delete(held(source));
   // A paired door that turns the company's own bearer away (no company policy has reached it yet) is the manager's to fix.
   throw failed(`${name}:http-${response.status}`, undefined, response.status === 401 ? 'door_refused' : undefined,
    [401, 403].includes(response.status) ? 'access denied' : undefined);
  }
  const { result } = await response.json().catch(() => { throw failed(`${name}:not-json`); });
  if (!result) { cache.delete(held(source)); throw failed(`${name}:refused`); }
  return result;
 };
 const call = async (name, args) => {
  const result = await rpc('tools/call', { name, arguments: args }, name);
  if (!result.structuredContent || result.isError) { cache.delete(held(source)); throw failed(`${name}:refused`); }
  return result.structuredContent;
 };
 return { installation_id: door.installation_id, url: door.url, rpc, call };
}

async function readTool(source, business, cache, signal) {
 const { installation_id, call } = await openDoor(source, business, cache, signal);
 // A second list of the same tool, opened with its own scope.
 const open = async scope => (await openDoor({ ...source, scope }, business, cache, signal)).call;
 const rows = await source.read(call, open).catch(error => { throw error.reason ? error : failed(`${source.tool}:shape`); });
 return { installation_id, rows };
}

// Each settled result is { app, tool, readable, reason, code } plus the events it found.
export async function pollToolEvents(sources, business, cache, signal) {
 const results = await Promise.allSettled(sources.map(async source => {
  const now = Date.now();
  const { installation_id, rows } = await readTool(source, business, cache, AbortSignal.any([signal, AbortSignal.timeout(20_000)]));
  if (source.people) return { ...rows, wrote: rows.wrote.filter(({ id, ticket, at }) => nativeId.test(id ?? '') && nativeId.test(ticket ?? '') && Number.isSafeInteger(at)) };
  return rows.flatMap(({ kind, id, subject, at }) => {
   if (typeof id !== 'string' || !nativeId.test(id) || typeof subject !== 'string' || !nativeId.test(subject) ||
       !Number.isSafeInteger(at) || at < now - lookbackMs || at > now + toolPollMs) return [];
   const key = createHash('sha256').update(JSON.stringify([installation_id, kind, id, at])).digest('hex');
   return [{ key, seat: source.seat, tool: source.tool, kind, id, subject, at: new Date(at).toISOString() }];
  });
 }));
 return results.map((result, index) => {
  const { app, tool, people } = sources[index];
  return result.status === 'fulfilled'
   ? { app, tool, readable: true, ...people ? { people, ...result.value, events: [] } : { events: result.value } }
   : { app, tool, readable: false, reason: result.reason?.reason ?? 'unknown', code: result.reason?.code, ended: result.reason?.ended, events: [] };
 });
}

export function queueToolEvents(events, rows) {
 const seen = { ...events.toolSeen }, now = Date.now(), toolSince = events.toolSince ?? now - firstLookMs;
 for (const [key, at] of Object.entries(seen)) if (at < now - rememberEventMs) delete seen[key];
 const pending = [...events.pending];
 for (const row of rows.flat().sort((a, b) => a.at.localeCompare(b.at))) {
  const at = Date.parse(row.at);
  if (at < toolSince || Object.hasOwn(seen, row.key)) continue;
  seen[row.key] = at;
  pending.push({ ...row, reason: 'tool_event' });
 }
 return events.toolSince && pending.length === events.pending.length && Object.keys(seen).length === Object.keys(events.toolSeen ?? {}).length
  ? events : { ...events, toolSince, toolSeen: seen, pending };
}

// Messages close together make one session: it starts once nobody has written for two minutes, and at the latest five minutes
// after the first one read. With the poll above, a single message has its manager within about four minutes, and people who
// never pause for two have one within about nine.
const quietMs = 2 * 60_000, longestMs = 5 * 60_000;
// A message is remembered for thirty days, and an older one never wakes. What waits at the very first read wakes nobody; the
// margin before it is for a message on its way in, or a clock that differs.
const rememberMs = 30 * 24 * 60 * 60_000, marginMs = 10 * 60_000;

// events.customers and events.inquiries, one for each tool people write to: `since` the first read, `seen` every message by id and
// time, so each wakes once, and `waiting` the ones no session has taken yet. One that is answered leaves by itself. A customer who
// writes again replaces the message that waited on that ticket and keeps its place (`from`), so steady writing cannot put the session off.
export function queuePeople(events, { people, wrote, reach, unread }) {
 const now = Date.now(), before = events[people];
 const since = before?.since ?? now - marginMs, oldest = Math.max(since, now - rememberMs);
 const seen = Object.fromEntries(Object.entries(before?.seen ?? {}).filter(([, at]) => at >= oldest));
 const fresh = wrote.filter(({ id, at }) => at >= oldest && !Object.hasOwn(seen, id));
 for (const { id, at } of fresh) seen[id] = at;
 const waited = before?.waiting ?? [];
 const waiting = waited.filter(row => wrote.some(({ id }) => id === row.id) || (row.held && unread)
  || (row.at <= reach && !wrote.some(({ ticket }) => ticket === row.ticket)));
 if (before) for (const row of fresh) waiting.push({ ...row, from: waited.find(({ ticket }) => ticket === row.ticket)?.from ?? row.at });
 return before && !fresh.length && waiting.length === waited.length && Object.keys(seen).length === Object.keys(before.seen).length
  ? events : { ...events, [people]: { since, seen, waiting } };
}

const peopleTools = Object.entries(doors).filter(([, door]) => door.people).map(([tool, { people }]) => ({ tool, people }));
// Everyone who waits, or only those in the tools named.
export const peopleWaiting = (events, tools) => peopleTools.filter(({ tool }) => !tools || tools.has(tool))
 .flatMap(({ tool, people }) => (events[people]?.waiting ?? []).map(row => ({ ...row, tool })));
// The events without the people a session took.
export function peopleTaken(events, taken) {
 if (!taken.length) return events;
 return { ...events, ...Object.fromEntries(peopleTools.filter(({ people }) => events[people]).map(({ tool, people }) => [people,
  { ...events[people], waiting: events[people].waiting.filter(row => !taken.some(({ id, tool: from }) => id === row.id && from === tool)) }])) };
}
export const peopleDue = waiting => waiting.length > 0
 && Date.now() >= Math.min(Math.max(...waiting.map(row => row.at)) + quietMs, Math.min(...waiting.map(row => row.from)) + longestMs);

// Says where each waits and what the tool itself knows of it, never what it is about: only reading it tells a stop from a question.
// `alone` is the time already set for the next session, when people outside are all that woke this one.
export function peopleReason(waiting, alone) {
 const some = (rows, one, many, where, name) => rows.length ? [`${rows.length} ${rows.length === 1 ? one : many} ${where}: ${rows.map(name).join(', ')}`] : [];
 const help = waiting.filter(row => row.tool === 'happytohelp'), held = help.filter(row => row.held), site = waiting.filter(row => row.tool === 'pane');
 return [...some(help.filter(row => !row.held), 'customer message waits', 'customer messages wait', 'for an answer in HappyToHelp', ({ id, ticket }) => `ticket ${ticket} message ${id}`),
  ...some(held, 'mail waits', 'mails wait', 'in HappyToHelp outside the queue, held aside (happytohelp.held_mail.read)', ({ id }) => `held mail ${id}`),
  ...some(site, 'inquiry from the website form waits', 'inquiries from the website form wait', 'in Pane (pane.inquiries.list)', ({ id }) => `inquiry ${id}`)].join('. ')
  + '. Do this first, and read them all before you answer any: a request to stop, to be deleted or from the press comes before ordinary questions'
  + '. What you may send has not changed, and where sending is off you draft and hold'
  + (alone ? `. You need not do your daily pass now: your next session stays at ${alone} unless you write another time` : '');
}
