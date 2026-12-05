import assert from 'node:assert/strict';
import { createHash, randomBytes, randomUUID } from 'node:crypto';
import { mkdtemp, readFile, rm, stat } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { beginNativeDraftConsent, handoffNativeDraftGrant } from './native-draft-consent.mjs';

test('a registered sponsor callback exchanges one state-bound S256 code and hands off only the selected job grant', async t => {
 const admission = { origin: 'https://support.example.test', issuer: 'https://business.example.test', clientId: 'specialist',
  installationId: randomUUID(), accountId: randomUUID(), principalId: randomUUID(), sourceCommit: randomBytes(20).toString('hex'), version: '0.1.0' };
 const redirectUri = 'https://custodian.example.test/callback?account=selected', accessToken = randomUUID();
 const scopes = ['support.drafts.prepare'], targets = [`projects/${admission.accountId}/draft-jobs/next`];
 const identity = { protocol: 'rer-delegation/1', provider: 'happytohelp', grantId: randomUUID(),
  installationId: admission.installationId, accountId: admission.accountId, principalId: admission.principalId,
  expiresAt: Date.now() + 60_000, scopes, targets };
 let challenge, exchanges = 0;
 const request = async (url, init) => {
  const { origin, pathname } = new URL(url);
  assert.equal(origin, admission.origin);
  assert.equal(init.redirect, 'error');
  assert.equal(init.credentials, 'omit');
  if (pathname === '/health') return Response.json({ status: 'ok', release: { version: admission.version, sourceCommit: admission.sourceCommit } });
  if (pathname === '/.well-known/oauth-protected-resource/mcp') return Response.json({ resource: origin + '/mcp',
   authorization_servers: [admission.issuer], scopes_supported: ['happytohelp.drafts.prepare'] });
  if (pathname === '/api/delegation/v1/token') {
   assert.equal(init.method, 'POST');
   assert.equal(init.body.get('client_id'), admission.clientId);
   assert.equal(init.body.get('redirect_uri'), redirectUri);
   assert.equal(init.body.get('grant_type'), 'authorization_code');
   assert.equal(createHash('sha256').update(init.body.get('code_verifier')).digest('base64url'), challenge);
   exchanges++;
   return Response.json({ token_type: 'Bearer', scope: scopes[0], access_token: accessToken, expires_in: 60 });
  }
  assert.equal(pathname, '/api/delegation/v1/identity');
  assert.equal(init.headers.Authorization, 'Bearer ' + accessToken);
  return Response.json(identity);
 };
 const start = async () => {
  const flow = await beginNativeDraftConsent({ admission, redirectUri, request });
  const authorize = new URL(flow.authorizationUrl);
  assert.equal(authorize.origin + authorize.pathname, admission.origin + '/delegation/authorize');
  const params = authorize.searchParams;
  assert.equal(params.get('scope'), scopes[0]);
  assert.deepEqual(JSON.parse(params.get('targets')), targets);
  assert.equal(params.get('account_id'), admission.accountId);
  assert.equal(params.get('code_challenge_method'), 'S256');
  assert.equal(params.has('code_verifier'), false);
  challenge = params.get('code_challenge');
  const callback = new URL(redirectUri);
  callback.searchParams.set('code', randomUUID());
  callback.searchParams.set('state', params.get('state'));
  return { flow, callback };
 };
 const { flow, callback } = await start();
 const wrong = new URL(callback);
 wrong.searchParams.set('state', randomUUID());
 await assert.rejects(flow.complete(wrong));
 await assert.rejects(flow.complete(callback.href.replace('custodian.', 'other.')));
 await assert.rejects(flow.complete(callback.href + '&code=extra'));
 assert.equal(exchanges, 0);
 const grant = await flow.complete(callback.href);
 await assert.rejects(flow.complete(callback));
 assert.equal(exchanges, 1);
 const company = await mkdtemp(join(tmpdir(), 'draft-consent-'));
 t.after(() => rm(company, { recursive: true, force: true }));
 const file = join(company, 'passes', 'native-draft-grant.json');
 await handoffNativeDraftGrant({ company, grant });
 assert.equal((await stat(file)).mode & 0o777, 0o600);
 assert.deepEqual(JSON.parse(await readFile(file, 'utf8')), { origin: admission.origin, clientId: admission.clientId, grantId: identity.grantId, access_token: accessToken });
 const expired = await start();
 expired.flow.cancel();
 await assert.rejects(expired.flow.complete(expired.callback));
 const widened = await start();
 identity.scopes = [...scopes, 'support.conversation.read'];
 await assert.rejects(widened.flow.complete(widened.callback));
 identity.scopes = scopes;
 identity.grantId = randomUUID();
 const refreshed = await start();
 const replacement = await refreshed.flow.complete(refreshed.callback);
 await assert.rejects(handoffNativeDraftGrant({ company, grant: replacement }));
 await handoffNativeDraftGrant({ company, grant: replacement, expectedGrantId: grant.grantId });
 await assert.rejects(handoffNativeDraftGrant({ company, grant: null, expectedGrantId: grant.grantId }));
 await handoffNativeDraftGrant({ company, grant, expectedGrantId: replacement.grantId });
 await handoffNativeDraftGrant({ company, grant: null, expectedGrantId: grant.grantId });
 await assert.rejects(stat(file), { code: 'ENOENT' });
});
