import { createHash, randomBytes, randomUUID } from 'node:crypto';
import { lstat, mkdir, open, rename, rm } from 'node:fs/promises';
import { isAbsolute, join } from 'node:path';
import { draftScope, draftTarget, jobGrant, nativeJson, servedRelease } from './native-draft.mjs';
import { takeLock } from './processes.mjs';
import { privateJson } from './specialist-work.mjs';

const refused = () => Error('Native draft consent could not be completed.');

// The registered callback owner keeps this flow in the initiating sponsor's
// private server-side session. Send only authorizationUrl to that browser.
// On cancellation, discard the flow. Never serialize it, log a URL or send
// the verifier to the browser. A process restart requires a fresh flow.
export async function beginNativeDraftConsent({ admission, redirectUri, request = fetch, signal }) {
 try {
  admission = structuredClone(admission);
  const callback = new URL(redirectUri);
  if (callback.protocol !== 'https:' || callback.username || callback.password || callback.hash ||
      callback.href !== redirectUri || ['code', 'state', 'error'].some(key => callback.searchParams.has(key))) throw refused();
  if (!await servedRelease(admission, nativeJson(admission.origin, request, signal))) throw refused();
  let verifier = randomBytes(32).toString('base64url');
  const challenge = createHash('sha256').update(verifier).digest('base64url');
  const state = randomBytes(32).toString('base64url');
  const url = new URL('/delegation/authorize', admission.origin);
  url.search = new URLSearchParams({ client_id: admission.clientId, account_id: admission.accountId,
   redirect_uri: redirectUri, response_type: 'code', state, scope: draftScope,
   targets: JSON.stringify([draftTarget(admission.accountId)]), code_challenge_method: 'S256', code_challenge: challenge });

  async function complete(callbackUrl) {
   try {
    const received = new URL(callbackUrl);
    const code = received.searchParams.get('code');
    const expected = new URL(redirectUri);
    expected.searchParams.set('code', code);
    expected.searchParams.set('state', state);
    if (!verifier || !code || code.length > 200 || received.href !== expected.href) throw refused();
    const usedVerifier = verifier;
    verifier = null; // Atomic in this process before any exchange or network wait.
    const json = nativeJson(admission.origin, request, signal);
    if (!await servedRelease(admission, json)) throw refused();
    const token = await json('/api/delegation/v1/token', { method: 'POST',
     headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
     body: new URLSearchParams({ grant_type: 'authorization_code', client_id: admission.clientId,
      redirect_uri: redirectUri, code, code_verifier: usedVerifier }) });
    if (token.token_type !== 'Bearer' || token.scope !== draftScope || !Number.isSafeInteger(token.expires_in) ||
        token.expires_in <= 0 || typeof token.access_token !== 'string' || !token.access_token || /\s/.test(token.access_token)) throw refused();
    const identity = await json('/api/delegation/v1/identity', { headers: { Authorization: `Bearer ${token.access_token}` } });
    const grant = { origin: admission.origin, clientId: admission.clientId, grantId: identity.grantId, access_token: token.access_token };
    if (!jobGrant(identity, admission, grant)) throw refused();
    return grant;
   } catch { throw refused(); }
  }
  return { authorizationUrl: url.href, complete, cancel: () => { verifier = null; } };
 } catch { throw refused(); }
}

// Run on the company's starter host as its service user. First install expects
// null. Refresh with a new consent and the current grant ID. Roll back under
// the same check using the still-authorized prior grant from private custody,
// or pass grant:null to remove the active file. Revoke obsolete grants in the
// sponsor's native Connected applications screen. The provider has no refresh token.
export async function handoffNativeDraftGrant({ company, grant, expectedGrantId = null }) {
 let unlock;
 try {
  if (!isAbsolute(company)) throw refused();
  if (grant !== null && (![grant?.grantId, grant?.clientId, grant?.access_token].every(field => typeof field === 'string' && field.length > 0) ||
      /\s/.test(grant.access_token) || new URL(grant.origin).origin !== grant.origin || !grant.origin.startsWith('https://'))) throw refused();
  const directory = join(company, 'passes');
  await mkdir(directory, { recursive: true, mode: 0o700 });
  const stat = await lstat(directory);
  if (!stat.isDirectory() || stat.uid !== process.getuid() || stat.mode & 0o022) throw refused();
  unlock = await takeLock({ folder: company });
  if (!unlock) throw Error('busy');
  await saveNativeDraftGrantLocked(directory, grant, expectedGrantId);
 } catch {
  throw Error('Private grant handoff could not complete. Check the expected grant and pass lock.');
 } finally { if (unlock) await unlock(); }
}

// Both callers own passes/.lock. Only replace the expected predecessor.
export async function saveNativeDraftGrantLocked(directory, grant, expectedGrantId) {
 let temporary;
 try {
  const destination = join(directory, 'native-draft-grant.json');
  const current = await privateJson(destination).then(value => {
   if (typeof value?.grantId !== 'string' || !value.grantId) throw refused();
   return value;
  }).catch(error => { if (error.code !== 'ENOENT') throw error; return null; });
  if ((current?.grantId ?? null) !== expectedGrantId) throw refused();
  if (grant === null) {
   if (current) await rm(destination);
   return;
  }
  const { origin, clientId, grantId, access_token } = grant;
  const path = join(directory, '.native-draft-grant-' + randomUUID());
  const file = await open(path, 'wx', 0o600);
  temporary = path;
  try {
   await file.writeFile(JSON.stringify({ origin, clientId, grantId, access_token }) + '\n');
   await file.sync();
  } finally { await file.close(); }
  await rename(temporary, destination);
  temporary = undefined;
 } finally { if (temporary) await rm(temporary, { force: true }); }
}
