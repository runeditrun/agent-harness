// The paired CLI and the native receiver share one HTTPS resource. Only these
// named methods are available to the two private adapters.
import { randomUUID } from 'node:crypto';
import { nativeJson } from './native-draft.mjs';

const contracts = {
 lamp: { listing: 'lamp', scopes: ['lamp:read', 'lamp:draft'], reads: ['lamp.components.list', 'lamp.incidents.read'],
  write: 'lamp.incidents.draft', classes: ['standard'] },
 spool: { listing: 'errors-workbench', scopes: ['spool:evidence', 'spool:issues'],
  reads: ['spool.issues.list', 'spool.issues.read', 'spool.issues.search'],
  write: 'spool.issues.update', classes: ['standard', 'live'] },
};

// These published/tested receivers predate the state/revision fence required
// for an imports-off issue grant. Even an old retained admission cannot use them.
const unfencedSpool = new Set([
 'a6a896bda86d609fdee1c51448a6828f2d262d00', 'ad52957d09fc72685d2b0d5b3e231227d59deb11',
]);

export const nativeSeat = (seed, admission) => Object.hasOwn(contracts, seed) &&
 contracts[seed].write === admission?.operation &&
 ['policyRevision', 'platformSourceCommit', 'sponsorId', 'revisionFence'].some(field => Object.hasOwn(admission, field));

const text = value => typeof value === 'string' && value.trim().length > 0;
const sameSet = (values, expected) => Array.isArray(values) && values.length === expected.length && expected.every(x => values.includes(x));
const httpsOrigin = origin => new URL(origin).protocol === 'https:' && new URL(origin).origin === origin;

export async function pairedSpecialist(seed, admission, business, signal, readOnly = false) {
 const { origin, issuer, installationId, sourceCommit, version, businessId, sponsorId, executorId, policyRevision } = admission;
 if (!httpsOrigin(origin) || !httpsOrigin(issuer) || ![installationId, version, businessId, sponsorId, executorId].every(text) ||
     !/^[0-9a-f]{40}$/.test(sourceCommit) || !/^[0-9a-f]{40}$/.test(admission.platformSourceCommit) ||
     !text(admission.platformVersionId) || !Number.isSafeInteger(policyRevision) || policyRevision < 1) throw Error('Incomplete admission');
 const contract = contracts[seed], resource = origin + '/mcp';
 const scopes = readOnly ? contract.scopes.slice(0, 1) : contract.scopes;
 const json = nativeJson(origin, fetch, signal);
 const checkRelease = async () => {
  const [health, platform] = await Promise.all([
   json('/health'), nativeJson(issuer, fetch, signal)('/api/version'),
  ]);
  if (platform.sha !== admission.platformSourceCommit || platform.version !== admission.platformVersionId) throw Error('Serving Platform changed');
  if (health.ok !== true || health.buildVersion !== version || health.deployment?.sourceSha !== sourceCommit) throw Error('Serving release changed');
  if (seed === 'spool' && !readOnly) {
   const fence = admission.revisionFence;
   if (unfencedSpool.has(sourceCommit) || fence?.sourceCommit !== sourceCommit ||
       !text(fence.versionId) || fence.versionId !== health.deployment.versionId) throw Error('Spool receiver awaits qualification');
  }
 };
 await checkRelease();
 const metadata = await json('/.well-known/oauth-protected-resource/mcp');
 if (metadata.resource !== resource || !sameSet(metadata.authorization_servers, [issuer]) ||
     !Array.isArray(metadata.scopes_supported) || !scopes.every(scope => metadata.scopes_supported.includes(scope))) throw Error('Pair unavailable');

 const access = await business('app.access', ['--args', JSON.stringify({ seed: contract.listing, installation_id: installationId, scopes })]);
 if (access.seed !== contract.listing || access.resource !== resource || access.installation_id !== installationId ||
     access.business_id !== businessId || !sameSet(access.scope?.split(' '), scopes)) throw Error('Wrong access');
 // The trusted CLI supplies this response. The native receiver verifies the
 // token signature, sponsor mapping, consent and policy on every native call.
 const parts = access.access_token.split('.');
 if (parts.length !== 3) throw Error('Invalid bearer');
 const claims = JSON.parse(Buffer.from(parts[1], 'base64url').toString());
 if (claims.iss !== issuer || claims.aud !== resource || claims.seed !== contract.listing || claims.business !== businessId ||
     claims.sub !== sponsorId || claims.act?.sub !== executorId || claims.client_id !== 'rer-business' || !text(claims.consent) ||
     !sameSet(claims.scope?.split(' '), scopes) || !Number.isSafeInteger(claims.exp) || claims.exp * 1000 <= Date.now()) throw Error('Wrong principal');

 const rpc = specialistRpc(json, origin, access.access_token);
 const methods = await nativeSpecialistMethods(rpc, policyRevision, contract, readOnly);
 return { ...methods, checkRelease };
}

export function specialistRpc(json, origin, token) {
 return async (method, params) => {
  const id = randomUUID(), protocol = '2025-11-25';
  const reply = await json('/mcp', {
   method: 'POST',
   headers: { Authorization: 'Bearer ' + token, Origin: origin, 'Content-Type': 'application/json',
    Accept: 'application/json, text/event-stream', 'MCP-Protocol-Version': protocol, 'Mcp-Method': method,
    ...(params.name && { 'Mcp-Name': params.name }) },
   body: JSON.stringify({ jsonrpc: '2.0', id, method, params: { ...params, _meta: { 'io.modelcontextprotocol/protocolVersion': protocol } } }),
  });
  if (reply.jsonrpc !== '2.0' || reply.id !== id || reply.error || !reply.result) throw Error('Native refusal');
  return reply.result;
 };
}

export async function nativeSpecialistMethods(rpc, policyRevision, contract, readOnly = false) {
 const { tools } = await rpc('tools/list', {});
 const invoke = async (name, args, write) => {
  if (write ? readOnly || name !== contract.write : !contract.reads.includes(name)) throw Error('Outside the seat');
  const tool = tools.find(tool => tool.name === name);
  if (tool?._meta?.['com.runeditrun/scope'] !== contract.scopes[write ? 1 : 0] ||
      tool.annotations?.readOnlyHint !== !write || tool.annotations.openWorldHint !== false ||
      !sameSet(tool._meta['com.runeditrun/classes'], write ? contract.classes : ['standard'])) throw Error('Ineligible method');
  const result = await rpc('tools/call', { name, arguments: args });
  const meta = result._meta, decision = meta?.['com.runeditrun/decision'];
  if (result.resultType !== 'complete' || result.isError !== false || !result.structuredContent || meta?.['com.runeditrun/error'] ||
      decision?.revision !== policyRevision || decision.disposition !== 'autonomous' ||
      decision.classes?.length !== 1 || decision.classes[0].class !== 'standard' || decision.classes[0].do !== 'autonomous' ||
      (decision.company_policy && decision.company_policy.decision !== 'allow')) throw Error('Native outcome held');
  return result.structuredContent;
 };
 return { read: (name, args) => invoke(name, args, false), write: (name, args) => invoke(name, args, true) };
}
