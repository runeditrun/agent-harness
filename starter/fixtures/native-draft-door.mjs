import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { once } from 'node:events';
import { createServer } from 'node:http';

const job = 'happytohelp.drafts.prepare';
const decisionId = randomUUID();
export const privateText = 'Fictitious requester and unsent reply';
export const admission = {
 origin: 'https://help.example', issuer: 'https://business.example', installationId: 'fixture-installation',
 accountId: 'fixture-workspace', sourceCommit: 'f'.repeat(40), version: '1.0.0', clientId: 'fixture-client',
 principalId: 'fixture-sponsor',
};

export async function nativeDraftDoor(t) {
 const grant = { origin: admission.origin, clientId: admission.clientId, grantId: randomUUID(), access_token: 'fictitious-draft-bearer' };
 const door = { mode: 'open', requests: [], attempts: [], receipts: new Map(), occupied: false, writes: 0, errors: [] };
 const server = createServer(async (req, res) => {
  const send = (status, value) => res.writeHead(status, { 'content-type': 'application/json' }).end(JSON.stringify(value));
  try {
   door.requests.push(req.method + ' ' + req.url);
   switch (req.method + ' ' + req.url) {
    case 'GET /health':
     assert.equal(req.headers.authorization, undefined);
     return send(200, { status: 'ok', release: { version: admission.version, sourceCommit: admission.sourceCommit } });
    case 'GET /.well-known/oauth-protected-resource/mcp':
     assert.equal(req.headers.authorization, undefined);
     return send(200, { resource: admission.origin + '/mcp', authorization_servers: [admission.issuer], scopes_supported: [job] });
    case 'GET /api/delegation/v1/identity':
     assert.equal(req.headers.authorization, 'Bearer ' + grant.access_token);
     return send(200, { protocol: 'rer-delegation/1', provider: 'happytohelp', installationId: admission.installationId,
      accountId: admission.accountId, principalId: admission.principalId, grantId: grant.grantId, expiresAt: Date.now() + 120_000,
      scopes: ['support.drafts.prepare'], targets: [`projects/${admission.accountId}/draft-jobs/next`] });
    case 'POST /mcp': {
     assert.equal(req.headers.authorization, 'Bearer ' + grant.access_token);
     let body = '';
     for await (const chunk of req) body += chunk;
     const { id, method, params } = JSON.parse(body);
     assert.equal(method, 'tools/call');
     assert.equal(params.name, job);
     assert.deepEqual(Object.keys(params.arguments), ['idempotency_key']);
     const key = params.arguments.idempotency_key;
     assert.match(key, /^[0-9a-f-]{36}$/i);
     door.attempts.push({ mode: door.mode, key });
     if (door.mode === 'denied') return send(403, { message: privateText });
     if (!door.receipts.has(key)) {
      const delta = door.occupied ? 0 : 1;
      door.receipts.set(key, { persisted_draft_delta: delta, delivery_delta: 0 });
      door.writes += delta;
      door.occupied = true;
     }
     if (door.mode === 'lost-response') return res.destroy();
     return send(200, { jsonrpc: '2.0', id, result: { resultType: 'complete', isError: false,
      content: [{ type: 'text', text: JSON.stringify(door.receipts.get(key)) }], structuredContent: door.receipts.get(key),
      _meta: { 'com.runeditrun/decision': { id: decisionId, revision: 1, disposition: 'autonomous', classes: [
       { class: 'standard', facts: { measure: 1 }, rule: 'fixture-standard', do: 'autonomous' },
       { class: 'sensitive', facts: { measure: 1, kind: 'support-content' }, rule: 'fixture-sensitive', do: 'autonomous' },
      ] } } } });
    }
    default: assert.fail('Unexpected native route');
   }
  } catch (error) {
   door.errors.push(error);
   send(400, {});
  }
 });
 server.listen(0, '127.0.0.1');
 await once(server, 'listening');
 t.after(() => new Promise(resolve => server.close(resolve)));
 return Object.assign(door, { grant, decisionId, origin: 'http://127.0.0.1:' + server.address().port });
}
