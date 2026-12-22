import { createHash } from 'node:crypto';

export const toolPollMs = 60_000;
const lookbackMs = 24 * 60 * 60_000;
const nativeId = /^[\w.:-]{1,200}$/;
const doors = {
 uptime: { scope: 'uptime:read', seat: 'status editor', read: uptimeIncidents },
 oncall: { scope: 'incidents:read', seat: 'on-call responder', read: oncallWatch },
 spool: { scope: 'spool:evidence', seat: 'triage engineer', read: spoolIssues },
};
// Spool's catalogue listing is errors-workbench; a company's row names the listing it chose.
const listings = { uptime: 'uptime', oncall: 'oncall', spool: 'spool', 'errors-workbench': 'spool' };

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
 if (kept && kept.until > Date.now()) return kept;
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
 const door = await access(source, business, cache, signal);
 const rpc = async (method, params, name = method) => {
  // The seed doors are stateless MCP. A redirect must never receive the bearer.
  const response = await fetch(door.url, {
   method: 'POST', redirect: 'error', signal,
   headers: { Authorization: `Bearer ${door.token}`, 'Content-Type': 'application/json',
    Accept: 'application/json, text/event-stream', Origin: door.origin, 'MCP-Protocol-Version': '2025-11-25' },
   body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params }),
  }).catch(() => { throw failed(signal.aborted ? 'timeout' : `${name}:network`); });
  if (!response.ok) {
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
 const rows = await source.read(call).catch(error => { throw error.reason ? error : failed(`${source.tool}:shape`); });
 return { installation_id, rows };
}

// Each settled result is { app, tool, readable, reason, code } plus the events it found.
export async function pollToolEvents(sources, business, cache, signal) {
 const results = await Promise.allSettled(sources.map(async source => {
  const now = Date.now();
  const { installation_id, rows } = await readTool(source, business, cache, AbortSignal.any([signal, AbortSignal.timeout(20_000)]));
  return rows.flatMap(({ kind, id, subject, at }) => {
   if (typeof id !== 'string' || !nativeId.test(id) || typeof subject !== 'string' || !nativeId.test(subject) ||
       !Number.isSafeInteger(at) || at < now - lookbackMs || at > now + toolPollMs) return [];
   const key = createHash('sha256').update(JSON.stringify([installation_id, kind, id, at])).digest('hex');
   return [{ key, seat: source.seat, tool: source.tool, kind, id, subject, at: new Date(at).toISOString() }];
  });
 }));
 return results.map((result, index) => {
  const { app, tool } = sources[index];
  return result.status === 'fulfilled'
   ? { app, tool, readable: true, events: result.value }
   : { app, tool, readable: false, reason: result.reason?.reason ?? 'unknown', code: result.reason?.code, ended: result.reason?.ended, events: [] };
 });
}

export function queueToolEvents(events, rows) {
 const seen = { ...events.toolSeen };
 const cutoff = Date.now() - lookbackMs;
 for (const [key, at] of Object.entries(seen)) if (at < cutoff) delete seen[key];
 const pending = [...events.pending];
 for (const row of rows.flat().sort((a, b) => a.at.localeCompare(b.at))) {
  if (Object.hasOwn(seen, row.key)) continue;
  seen[row.key] = Date.parse(row.at);
  pending.push({ ...row, reason: 'tool_event' });
 }
 return pending.length === events.pending.length && Object.keys(seen).length === Object.keys(events.toolSeen ?? {}).length
  ? events : { ...events, toolSeen: seen, pending };
}
