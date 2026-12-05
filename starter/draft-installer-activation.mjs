// Promotion consumes the staged bearer by rename under passes/.lock. If the
// runner exits between converting the stage and renaming it, verify it again.
import { randomUUID } from 'node:crypto';
import { rename, rm, writeFile } from 'node:fs/promises';
import { isDeepStrictEqual } from 'node:util';
import { join } from 'node:path';
import { installerScope, optionalPrivate } from './draft-installer.mjs';
import { jobGrant } from './native-draft.mjs';

async function replacePrivate(file, value) {
 const temp = file + '.' + randomUUID();
 try {
  await writeFile(temp, JSON.stringify(value) + '\n', {flag:'wx', mode:0o600, flush:true});
  await rename(temp, file);
 } finally { await rm(temp, {force:true}); }
}

export function candidateGrant(stage, issued, setup, binding, predecessor, attemptedAt) {
 // The Base CLI only stages a response containing token. A converted stage
 // must also have our matching, non-secret verification record.
 if (!issued.token) {
  const meta = issued.installer;
  if (!stage.attempt?.verifiedId || stage.attempt.verifiedId !== issued.grantId ||
      meta?.binding !== binding || meta.predecessor !== predecessor || meta.attemptedAt !== attemptedAt ||
      meta.agentId !== 'installer:' + setup.installer.agentId || issued.origin !== setup.origin ||
      issued.clientId !== 'installer-grant:' + issued.grantId || !/^rerg_[0-9a-f]{64}$/.test(issued.access_token) ||
      !Number.isSafeInteger(meta.expiresAt) || !(meta.expiresAt <= meta.issuerExpiresAt)) return null;
  return issued;
 }
 const issuerExpiresAt = Date.parse(issued.expires_at);
 if (!Number.isSafeInteger(issuerExpiresAt) || issued.id === predecessor ||
     (stage.attempt?.verifiedId && stage.attempt.verifiedId !== issued.id) ||
     issued.agent?.id !== 'installer:' + setup.installer.agentId || issued.sponsor?.id !== setup.principalId ||
     issued.job !== setup.installer.job || !isDeepStrictEqual(issued.scopes, [installerScope]) ||
     !/^rerg_[0-9a-f]{64}$/.test(issued.token)) return null;
 return { origin: setup.origin, clientId: 'installer-grant:' + issued.id, grantId: issued.id, access_token: issued.token,
  installer: { binding, predecessor, attemptedAt, agentId: issued.agent.id, issuerExpiresAt, expiresAt: issuerExpiresAt } };
}

export async function verifiedIdentity(json, setup, grant) {
 if (grant.installer.expiresAt <= Date.now()) return { held:'grant expired, renewal authority unavailable' };
 let identity;
 try {
  identity = await json('/api/delegation/v1/identity', { headers: { Authorization: 'Bearer ' + grant.access_token } });
 } catch (error) {
  return { held: [401,403].includes(error.status) ? 'native authorization refused' : 'native verification unavailable' };
 }
 if (!identity || !jobGrant(identity, setup, grant)) return { held:'native identity mismatch' };
 return { expiresAt: Math.min(identity.expiresAt, grant.installer.expiresAt) };
}

export async function promote(directory, stage, active, retained, authorize) {
 const { predecessor, binding, attemptedAt, expiresAt } = retained.installer;
 const destination = join(directory, 'native-draft-grant.json');
 if (predecessor !== (active?.grantId ?? null) || !isDeepStrictEqual(active, await optionalPrivate(destination))) throw Error();
 await replacePrivate(stage.request, {binding, predecessor, at:attemptedAt, verifiedId:retained.grantId});
 await replacePrivate(stage.output, retained);
 await authorize();
 if (expiresAt <= Date.now()) throw Error();
 await rename(stage.output, destination);
}
