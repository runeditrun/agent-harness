import { createHash } from 'node:crypto';
import { lstat, readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { acceptedOncallTrigger } from './oncall-incident-note.mjs';

export const toolPollMs = 60_000;
const lookbackMs = 24 * 60 * 60_000;
const nativeId = /^[\w.:-]{1,200}$/;
const doors = {
 uptime: { scope: 'uptime:read', kind: 'check_down', seat: 'status editor', read: uptimeIncidents },
 oncall: { scope: 'incidents:read', kind: 'alert_raised', seat: 'on-call responder', read: oncallAlerts },
};

export async function toolSources(folder) {
 const path = join(folder, 'tool-watch.json');
 const info = await lstat(path).catch(error => {
  if (error.code !== 'ENOENT') throw error;
 });
 if (!info) return [];
 if (!info.isFile() || info.uid !== process.getuid() || info.mode & 0o077) throw Error('Tool watch settings must be private.');
 const settings = JSON.parse(await readFile(path, 'utf8'));
 return Object.entries(settings).map(([seed, options]) => {
  const after = Date.parse(options?.after);
  const installation_id = options?.installation_id;
  const origin = new URL(options?.origin);
  if (!Object.hasOwn(doors, seed) || !Number.isFinite(after) || !nativeId.test(installation_id ?? '') ||
      origin.protocol !== 'https:' || origin.origin !== options.origin || origin.port) throw Error('Invalid tool watch source.');
  return { seed, after, installation_id, origin: origin.origin, ...doors[seed] };
 });
}

async function uptimeIncidents(call, targetId) {
 const { items } = await call('uptime.monitors.list', {});
 const rows = [];
 for (const monitor of items) {
  if ((targetId && monitor.id !== targetId) || !monitor.enabled || !['Failing', 'Recovering'].includes(monitor.current?.state)) continue;
  const { incidents } = await call('uptime.reports.read', { id: monitor.id, period: '24h' });
  for (const incident of incidents) {
   if (!incident.imported && incident.endedAt === null) rows.push({ id: incident.id, subject: monitor.id, at: incident.startedAt });
  }
 }
 return rows;
}

async function oncallAlerts(call, targetId) {
 const rows = [];
 let cursor;
 const seen = targetId && new Set();
 do {
  const { data } = await call('oncall.alerts.list', { state: 'active', limit: 100, ...(targetId && { service: targetId }), ...(cursor && { cursor }) });
  for (const alert of data.alerts) {
   const trigger = targetId ? acceptedOncallTrigger(alert, targetId) : alert.observations.find(row => row.intent === 'trigger');
   if (trigger) rows.push({ id: alert.id, subject: alert.id, at: Date.parse(trigger.acceptedAt) });
  }
  if (data.nextCursor && data.nextCursor === cursor) throw Error('Alert pages did not advance.');
  cursor = data.nextCursor;
  if (seen && cursor !== undefined) {
   if (typeof cursor !== 'string' || !cursor || seen.has(cursor)) throw Error('Alert pages did not advance.');
   seen.add(cursor);
  }
 } while (cursor);
 return rows;
}

// A failed read carries a short reason for the watch receipt: where it stopped and the refusal code, never a message or payload.
const failed = (reason, cause) => Object.assign(Error('The tool watch could not read its paired door.'), { reason, ended: cause?.ended });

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
  if (!result?.structuredContent || result.isError) throw failed(`${name}:refused`);
  return result.structuredContent;
 }).catch(error => { throw error.reason ? error : failed(`${seed}:shape`); });
}

function observationRows(source, sampled, now) {
 return sampled.flatMap(({ id, subject, at }) => {
  if (typeof id !== 'string' || !nativeId.test(id) || typeof subject !== 'string' || !nativeId.test(subject) ||
      !Number.isSafeInteger(at) || at < Math.max(source.after, now - lookbackMs) || at > now + toolPollMs) return [];
  const key = createHash('sha256').update(JSON.stringify([source.installation_id, source.kind, id])).digest('hex');
  return [{ key, seat: source.seat, kind: source.kind, id, subject, at: new Date(at).toISOString() }];
 });
}

export async function nativeIncidentObservations(seed, admission, read) {
 const after = Date.parse(admission.after);
 if (!Object.hasOwn(doors, seed) || !Number.isFinite(after) ||
     ![admission.targetId, admission.installationId].every(value => typeof value === 'string' && nativeId.test(value))) {
  throw Error('Incomplete native observation admission');
 }
 const door = doors[seed];
 const sampled = await door.read(read, admission.targetId);
 return observationRows({ ...door, installation_id: admission.installationId, after }, sampled, Date.now());
}

export async function pollToolEvents(sources, business, signal) {
 return Promise.allSettled(sources.map(async source => {
  const now = Date.now();
  const sampled = await readTool(source, business, AbortSignal.any([signal, AbortSignal.timeout(20_000)]));
  return observationRows(source, sampled, now);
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
