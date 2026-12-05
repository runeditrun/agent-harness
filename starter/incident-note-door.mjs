// Native credentials stay in the manager's private client store. Admission
// identifies the grant and the exact release whose note effects were qualified.
import { createHash, randomUUID } from 'node:crypto';
import { isAbsolute } from 'node:path';
import { nativeJson } from './native-draft.mjs';
import { privateJson } from './specialist-work.mjs';

const contracts = {
 uptime: { read: ['uptime.monitors.list', 'uptime.reports.read', 'uptime.incidents.read'],
  scopes: ['uptime:read', 'uptime:operate'], note: 'uptime.incidents.note', classes: ['standard', 'destructive'] },
 oncall: { read: ['oncall.alerts.list', 'oncall.incidents.list', 'oncall.incidents.read'],
  scopes: ['incidents:read', 'incidents:write'], note: 'oncall.notes.add', classes: ['standard', 'sensitive'] },
};
// These releases cannot issue a native responder credential. Their add also
// lacks the incident-open fence and attributable recovery needed for admission.
const heldUptimeVersions = new Set(['0.5.57', '0.5.58']);
const heldUptimeSources = new Set([
 '589affa3df59daddbdfdb5a28414a8cf81c0ef23', 'a288a255052e19241aa57cdd6d1acec4847aabac',
]);
const sameSet = (a, b) => Array.isArray(a) && a.length === b.length && b.every(x => a.includes(x));
const nativeId = value => typeof value === 'string' && /^[\w.:-]{1,200}$/.test(value);
const httpsOrigin = value => new URL(value).protocol === 'https:' && new URL(value).origin === value;
const text = value => typeof value === 'string' && value.trim().length > 0;
const dispositions = ['autonomous', 'review', 'approval'];

export function noteAdmission(seat) {
 if (!seat?.incidentNote) return;
 return { ...seat.incidentNote, origin: seat.origin, issuer: seat.issuer, installationId: seat.installationId };
}

function completedDecision(meta, admission, seed) {
 const decision = meta?.['com.runeditrun/decision'];
 if (!text(decision?.id) || decision.revision !== admission.policyRevision || !Array.isArray(decision.classes)) return false;
 const classes = decision.classes.map(row => row?.class);
 if (!sameSet(classes, ['standard']) && !sameSet(classes, ['standard', 'sensitive'])) return false;
 const ranks = decision.classes.map(row => text(row.rule) ? dispositions.indexOf(row.do) : -1);
 const company = decision.company_policy;
 if (ranks.includes(-1) || (company !== undefined && !['allow', 'hold'].includes(company?.decision))) return false;
 const disposition = company?.decision === 'hold' ? 'approval' : dispositions[Math.max(...ranks)];
 if (decision.disposition !== disposition) return false;
 if (disposition === 'review') return text(meta['com.runeditrun/review']?.id);
 if (disposition === 'approval') {
  if (seed !== 'oncall') return false;
  const receipt = meta['com.runeditrun/receipt'];
  return text(receipt?.approval_id) && receipt.prepared_by?.agent?.id === `oncall-client:${admission.clientId}` &&
   receipt.prepared_by?.for?.id === admission.principalId && Array.isArray(receipt.approved_by) &&
   receipt.approved_by.length > 0 && receipt.approved_by.every(text);
 }
 return true;
}

export async function incidentNoteDoor(seed, admission, signal) {
 if (!Object.hasOwn(contracts, seed)) throw Error('Unknown incident note door');
 const contract = contracts[seed];
 const { origin, issuer, installationId, sourceCommit, version, targetId, principalId, clientId, policyRevision, grantFile } = admission;
 if (seed === 'uptime' && (heldUptimeVersions.has(version) || heldUptimeSources.has(sourceCommit))) {
  throw Error('Uptime incident note writer awaits qualification');
 }
 if (!httpsOrigin(origin) || !httpsOrigin(issuer) || !text(grantFile) || !isAbsolute(grantFile) ||
     !/^[0-9a-f]{40}$/.test(sourceCommit) || !text(version) || ![installationId, targetId, principalId, clientId].every(nativeId) ||
     !Number.isSafeInteger(policyRevision) || policyRevision < 1) throw Error('Incomplete incident admission');

 signal?.throwIfAborted();
 const grant = await privateJson(grantFile);
 const token = grant.access_token;
 if (grant.origin !== origin || grant.installationId !== installationId || grant.principalId !== principalId ||
     grant.clientId !== clientId || !sameSet(grant.targets, [targetId]) || !sameSet(grant.scopes, contract.scopes) ||
     typeof token !== 'string' || !/^[\x21-\x7e]{32,200}$/.test(token) || token.split('.').length === 3 ||
     createHash('sha256').update(token).digest('hex') !== admission.credentialSha256 ||
     (grant.expiresAt !== undefined && (!Number.isSafeInteger(grant.expiresAt) || grant.expiresAt <= Date.now()))) {
  throw Error('Native incident grant unavailable');
 }
 const binding = createHash('sha256').update(JSON.stringify([seed, origin, issuer, installationId, sourceCommit,
  principalId, clientId, targetId, token])).digest('hex');
 const json = nativeJson(origin, fetch, signal);
 const [health, resource] = await Promise.all([
  json('/health'), json('/.well-known/oauth-protected-resource/mcp'),
 ]);
 if (health.ok !== true || health.status !== 'ok' || health.buildVersion !== version ||
     health.deployment?.sourceSha !== sourceCommit) throw Error('Native release changed');
 if (resource.resource !== origin + '/mcp' || !sameSet(resource.authorization_servers, [issuer]) ||
     !Array.isArray(resource.scopes_supported) || !contract.scopes.every(scope => resource.scopes_supported.includes(scope))) {
  throw Error('Native door changed');
 }

 const rpc = async (method, params) => {
  if (grant.expiresAt !== undefined && grant.expiresAt <= Date.now()) throw Error('Native grant expired');
  const id = randomUUID();
  const reply = await json('/mcp', { method: 'POST', headers: {
   Authorization: 'Bearer ' + token, Origin: origin, 'Content-Type': 'application/json',
   Accept: 'application/json, text/event-stream', 'MCP-Protocol-Version': '2025-11-25',
  }, body: JSON.stringify({ jsonrpc: '2.0', id, method, params }) });
  if (reply.id !== id || reply.jsonrpc !== '2.0' || reply.error || !reply.result) throw Error('Native call refused');
  return reply.result;
 };
 const tools = (await rpc('tools/list', {})).tools;
 const note = tools.find(tool => tool.name === contract.note);
 if (note?.annotations?.openWorldHint !== false || note.annotations.readOnlyHint !== false ||
     note._meta?.['com.runeditrun/scope'] !== contract.scopes[1] ||
     !sameSet(note._meta['com.runeditrun/classes'], contract.classes)) throw Error('Native note unavailable');

 const invoke = async (name, args) => {
  const result = await rpc('tools/call', { name, arguments: args });
  const meta = result._meta;
  if (result.isError !== false || result.resultType !== 'complete' || !result.structuredContent ||
      !completedDecision(meta, admission, seed) || Object.hasOwn(meta, 'com.runeditrun/error') ||
      Object.hasOwn(meta, 'com.runeditrun/approval')) throw Error('Native outcome held');
  return result.structuredContent;
 };
 return { binding, read(name, args) {
  if (!contract.read.includes(name)) throw Error('Outside incident read scope');
  return invoke(name, args);
 }, write(command, key) {
  if (command.name !== contract.note) throw Error('Outside incident note scope');
  return invoke(contract.note, { ...command.args, idempotency_key: key });
 } };
}
