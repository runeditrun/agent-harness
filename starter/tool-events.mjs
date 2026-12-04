import { createHash } from 'node:crypto';
import { lstat, readFile } from 'node:fs/promises';
import { join } from 'node:path';

export const toolPollMs = 60_000;
const lookbackMs = 24 * 60 * 60_000;
const nativeId = /^[\w.:-]{1,200}$/;
const routeId = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
// Each watch reads one seed's door. oncall_drill reads the one isolated drill route the manager prepared, never ordinary alerts.
const doors = {
 uptime: { seed: 'uptime', scope: 'uptime:read', kind: 'check_down', seat: 'status editor', read: uptimeIncidents },
 oncall: { seed: 'oncall', scope: 'incidents:read', kind: 'alert_raised', seat: 'on-call responder', read: oncallAlerts },
 oncall_drill: { seed: 'oncall', scope: 'drills:read', kind: 'drill_opened', seat: 'on-call responder', read: drillAlert },
};

function drillRoute(watch, route) {
 if (watch !== 'oncall_drill') return route === undefined ? {} : null;
 const { source, service, id } = route ?? {};
 if (!nativeId.test(source ?? '') || !nativeId.test(service ?? '') || !routeId.test(id ?? '') || Object.keys(route).length !== 3) return null;
 return { route: { source, service, id } };
}

export async function toolSources(folder) {
 const path = join(folder, 'tool-watch.json');
 const info = await lstat(path).catch(error => {
  if (error.code !== 'ENOENT') throw error;
 });
 if (!info) return [];
 if (!info.isFile() || info.uid !== process.getuid() || info.mode & 0o077) throw Error('Tool watch settings must be private.');
 const settings = JSON.parse(await readFile(path, 'utf8'));
 return Object.entries(settings).map(([watch, options]) => {
  const after = Date.parse(options?.after);
  const installation_id = options?.installation_id;
  const origin = new URL(options?.origin);
  const route = Object.hasOwn(doors, watch) && drillRoute(watch, options.route);
  if (!route || !Number.isFinite(after) || !nativeId.test(installation_id ?? '') ||
      origin.protocol !== 'https:' || origin.origin !== options.origin || origin.port) throw Error('Invalid tool watch source.');
  return { watch, after, installation_id, origin: origin.origin, ...doors[watch], ...route };
 });
}

async function uptimeIncidents(call) {
 const { items } = await call('uptime.monitors.list', {});
 const rows = [];
 for (const monitor of items) {
  if (!monitor.enabled || !['Failing', 'Recovering'].includes(monitor.current?.state)) continue;
  const { incidents } = await call('uptime.reports.read', { id: monitor.id, period: '24h' });
  for (const incident of incidents) {
   if (!incident.imported && incident.endedAt === null) rows.push({ id: incident.id, subject: monitor.id, at: incident.startedAt });
  }
 }
 return rows;
}

// The isolated route holds at most one suppressed alert: its opening and its recovery are each one event.
async function drillAlert(call, { route }) {
 const { route: found } = await call('oncall.drills.inspect', route);
 if (found?.id !== route.id || found.key !== route.id) throw Error('The drill route did not match.');
 const alert = found.alert;
 if (!alert) return [];
 if (alert.suppressed !== true) throw Error('A drill alert must be suppressed.');
 const rows = [{ id: alert.id, subject: route.id, at: Date.parse(alert.openedAt) }];
 if (alert.recoveredAt) rows.push({ id: alert.id, subject: route.id, at: Date.parse(alert.recoveredAt), kind: 'drill_recovered' });
 return rows;
}

async function oncallAlerts(call) {
 const rows = [];
 let cursor;
 do {
  const { data } = await call('oncall.alerts.list', { state: 'active', limit: 100, ...(cursor && { cursor }) });
  for (const alert of data.alerts) {
   const trigger = alert.observations.find(row => row.intent === 'trigger');
   if (trigger) rows.push({ id: alert.id, subject: alert.id, at: Date.parse(trigger.acceptedAt) });
  }
  if (data.nextCursor && data.nextCursor === cursor) throw Error('Alert pages did not advance.');
  cursor = data.nextCursor;
 } while (cursor);
 return rows;
}

// A failed read carries a short reason for the watch receipt: where it stopped and the refusal code, never a message or payload.
const failed = (reason, cause) => Object.assign(Error('The tool watch could not read its paired door.'), { reason, ended: cause?.ended });

// A door's own refusal code (approval_required, not_found, insufficient_scope), never its message.
const doorCode = result => {
 const code = result?._meta?.['com.runeditrun/error']?.code;
 return typeof code === 'string' && /^[a-z][a-z0-9_]{0,63}$/.test(code) ? code : 'refused';
};

async function readTool(source, business, signal) {
 const { seed, scope, installation_id } = source;
 const args = JSON.stringify({ seed, scopes: [scope], installation_id });
 const access = await business('app.access', ['--args', args], signal).catch(error => {
  throw failed(signal.aborted ? 'timeout' : `access:${error.code ?? 'refused'}`, error);
 });
 const url = `${source.origin}/mcp`;
 if (access.resource !== url || access.installation_id !== installation_id ||
     access.seed !== seed || !access.access_token) throw failed(`access:${access.status ?? 'invalid'}`);
 return source.read(async (name, args) => {
  // The seed doors are stateless MCP. A redirect must never receive the bearer.
  const response = await fetch(url, {
   method: 'POST', redirect: 'error', signal,
   headers: { Authorization: `Bearer ${access.access_token}`, 'Content-Type': 'application/json',
    Accept: 'application/json, text/event-stream', Origin: source.origin, 'MCP-Protocol-Version': '2025-11-25' },
   body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name, arguments: args } }),
  }).catch(() => { throw failed(signal.aborted ? 'timeout' : `${name}:network`); });
  if (!response.ok) throw failed(`${name}:http-${response.status}`);
  const { result } = await response.json().catch(() => { throw failed(`${name}:not-json`); });
  if (!result?.structuredContent || result.isError) throw failed(`${name}:${doorCode(result)}`);
  return result.structuredContent;
 }, source).catch(error => { throw error.reason ? error : failed(`${source.watch}:shape`); });
}

export async function pollToolEvents(sources, business, signal) {
 return Promise.allSettled(sources.map(async source => {
  const now = Date.now();
  const sampled = await readTool(source, business, AbortSignal.any([signal, AbortSignal.timeout(20_000)]));
  return sampled.flatMap(({ id, subject, at, kind = source.kind }) => {
   if (typeof id !== 'string' || !nativeId.test(id) || typeof subject !== 'string' || !nativeId.test(subject) ||
       !Number.isSafeInteger(at) || at < Math.max(source.after, now - lookbackMs) || at > now + toolPollMs) return [];
   const key = createHash('sha256').update(JSON.stringify([source.installation_id, kind, id])).digest('hex');
   return [{ key, seat: source.seat, kind, id, subject, at: new Date(at).toISOString() }];
  });
 }));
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
