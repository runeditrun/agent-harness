import { randomUUID } from 'node:crypto';
import { fields, pendingDraftApproval, wakeKey } from './native-draft-decision.mjs';
import { workProjection, countProjection, executionReceipt, resource } from './native-draft-wire.mjs';

const job = 'happytohelp.drafts.prepare';
export const draftScope = 'support.drafts.prepare';
export const draftTarget = accountId => `projects/${accountId}/draft-jobs/next`;
const protocol = '2026-07-28';
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const only = (items, value) => Array.isArray(items) && items.length === 1 && items[0] === value;
const text = value => typeof value === 'string' && value.length > 0;

function canonicalOrigin(origin) {
 const url = new URL(origin);
 return url.protocol === 'https:' && url.origin === origin;
}

function validReceiver(admission) {
 return canonicalOrigin(admission.origin) &&
  typeof admission.issuer === 'string' && new URL(admission.issuer).protocol === 'https:' &&
  /^[a-f0-9]{40}$/.test(admission.sourceCommit) && text(admission.version) &&
  [admission.installationId, admission.accountId, admission.principalId].every(text);
}

export function jobGrant(identity, admission, grant) {
 const installer = grant.installer;
 const attributed = installer
  ? identity.expiresAt <= installer.issuerExpiresAt && text(installer.agentId) && identity.agentId === installer.agentId &&
    identity.clientId === grant.clientId && grant.clientId === 'installer-grant:' + grant.grantId
  : !identity.clientId?.startsWith('installer-grant:');
 return attributed &&
  identity.protocol === 'rer-delegation/1' && identity.provider === 'happytohelp' &&
  identity.installationId === admission.installationId && identity.accountId === admission.accountId &&
  identity.principalId === admission.principalId && uuid.test(identity.grantId) && identity.grantId === grant.grantId &&
  Number.isSafeInteger(identity.expiresAt) && identity.expiresAt > Date.now() &&
  only(identity.scopes, draftScope) && only(identity.targets, draftTarget(admission.accountId));
}

export function nativeJson(origin, request, signal) {
 const timeout = AbortSignal.timeout(20_000);
 const active = signal ? AbortSignal.any([signal, timeout]) : timeout;
 return async (path, options = {}, requireJson = false, decode = response => response.json()) => {
  active.throwIfAborted();
  const response = await request(origin + path, { ...options, signal: active,
   redirect: 'error', credentials: 'omit', cache: 'no-store' });
  if (response.status !== 200 || response.redirected ||
      (requireJson && response.headers.get('content-type')?.split(';', 1)[0].trim().toLowerCase() !== 'application/json')) throw Object.assign(Error('Unavailable'), {status:response.status});
  const value = await decode(response);
  active.throwIfAborted();
  return value;
 };
}

export async function servedRelease(admission, json) {
 return text(admission.clientId) && servedDraftReceiver(admission, json);
}

export async function servedDraftReceiver(admission, json) {
 if (!validReceiver(admission)) return false;
 const health = await json('/health');
 if (health.status !== 'ok' || health.release?.version !== admission.version ||
     health.release.sourceCommit !== admission.sourceCommit) return false;
 // Paired discovery selects the seed's signed Business policy mode.
 const metadata = await json('/.well-known/oauth-protected-resource/mcp');
 return metadata.resource === `${admission.origin}/mcp` && only(metadata.authorization_servers, admission.issuer) &&
  Array.isArray(metadata.scopes_supported) && metadata.scopes_supported.includes(job);
}

// Earlier .66 Workers accepted a wake UUID as an unbound prepare-next key, and
// every Worker still does for a non-installer grant. 0.4.67 is the first signed
// release whose installer door refuses a key that is not this grant's wake.
// Which release serves is the manager's signed take (releaseTaken), checked on
// every installer call; the private admission must still adopt that source.
const stable = /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/;
export function draftRelease(release) {
 const parts = typeof release?.version === 'string' && stable.exec(release.version);
 if (!parts || typeof release.sourceCommit !== 'string' || !/^[a-f0-9]{40}$/.test(release.sourceCommit)) return false;
 const [major, minor, patch] = parts.slice(1).map(Number);
 return major > 0 || minor > 4 || (minor === 4 && patch >= 67);
}
export const compatibleDraftWork = admission => draftRelease(admission) && admission.draftWork?.sourceCommit === admission.sourceCommit;

async function nativeDraftCall({ admission, grant, running, beforeCall, signal, request = fetch }, method, params, boundWork) {
 if (boundWork && (!compatibleDraftWork(admission) || !grant.installer)) return null;
 if (grant.origin !== admission.origin || grant.clientId !== admission.clientId || !uuid.test(grant.grantId) ||
     !text(grant.access_token) || /\s/.test(grant.access_token) || signal?.aborted || await running() !== true) return null;
 const json = nativeJson(admission.origin, request, signal);
 if (!await servedRelease(admission, json)) return null;
 const headers = { Authorization: `Bearer ${grant.access_token}` };
 const identity = await json('/api/delegation/v1/identity', { headers });
 if (!jobGrant(identity, admission, grant) || await running() !== true) return null;
 signal?.throwIfAborted();
 if (beforeCall !== undefined && await beforeCall() !== true) return null;
 if (identity.expiresAt <= Date.now() || (grant.installer && grant.installer.expiresAt <= Date.now())) return null;
 const id = randomUUID();
 return json('/mcp', {
  method: 'POST',
  headers: { ...headers, Origin: admission.origin, 'Content-Type': 'application/json', Accept: 'application/json, text/event-stream',
   'MCP-Protocol-Version': protocol, 'Mcp-Method': method, 'Mcp-Name': params.uri ?? params.name },
  body: JSON.stringify({ jsonrpc: '2.0', id, method, params: { ...params, _meta: { 'io.modelcontextprotocol/protocolVersion': protocol } } }),
 }, true, async response => {
  const installerWrite = grant.installer && method === 'tools/call';
  if (installerWrite && response.url !== admission.origin + '/mcp') return null;
  const rpc = await response.json();
  if (!fields(rpc, ['jsonrpc', 'id', 'result']) || rpc.jsonrpc !== '2.0' || rpc.id !== id) return null;
  const execution = installerWrite ? response.headers.get('Rer-Execution-Receipt') : null;
  return { result: rpc.result, identity, execution };
 });
}

export async function readNativeDraftWork(options) {
 try {
  const call = await nativeDraftCall(options, 'resources/read', { uri: resource }, true);
  return call && workProjection(call.result, options.admission);
 } catch { return null; }
}

// An interrupted write may have committed. Only the original key can reconcile it.
export async function prepareNativeDraft(options) {
 try {
  const { key, boundWork = false } = options;
  if (typeof boundWork !== 'boolean' || typeof key !== 'string' || !(boundWork ? wakeKey(key) : uuid.test(key))) return null;
  const call = await nativeDraftCall(options, 'tools/call', { name: job, arguments: { idempotency_key: key } }, boundWork);
  if (!call) return null;
  let installer;
  if (options.grant.installer) {
   const approval = pendingDraftApproval(call.result, options.admission.origin);
   if (approval) {
    if (call.execution !== null) return null;
    await options.onApproval?.(approval);
    return null;
   }
   installer = { identity: call.identity, approval: options.approval, firstSend: options.firstSend ?? true,
    execution: executionReceipt(call.execution) };
  }
  return countProjection(call.result, options.admission, installer);
 } catch { return null; }
}
