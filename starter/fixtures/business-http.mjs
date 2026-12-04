import assert from 'node:assert/strict';
import { createHash, randomUUID } from 'node:crypto';
import { mkdir, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { join } from 'node:path';

// Supply the installed rer CLI with a private local pairing and serve its real token exchange and MCP calls.
export async function businessHttp(t, root, call) {
 const device = 'bz_device_' + randomUUID(), bearer = 'bz_task_' + randomUUID();
 const server = createServer(async (req, res) => {
  const send = (value, status = 200) => {
   res.writeHead(status, { 'Content-Type': 'application/json' });
   res.end(JSON.stringify(value));
  };
  try {
   assert.equal(req.method, 'POST');
   const chunks = [];
   for await (const chunk of req) chunks.push(chunk);
   const body = JSON.parse(Buffer.concat(chunks).toString());
   if (req.url === '/api/business/executors/token') {
    assert.ok(req.headers.authorization === 'Bearer ' + device);
    assert.deepEqual(body, { audience: 'mcp' });
    return send({ access_token: bearer, token_type: 'Bearer', audience: origin + '/api/business/mcp',
     task_id: null, expires_in: 300, expires_at: new Date(Date.now() + 300_000).toISOString() });
   }
   assert.equal(req.url, '/api/business/mcp');
   assert.ok(req.headers.authorization === 'Bearer ' + bearer);
   assert.equal(body.jsonrpc, '2.0');
   assert.equal(req.headers['mcp-protocol-version'], '2025-11-25');
   if (body.method === 'notifications/initialized') return send(undefined, 202);
   if (body.method === 'initialize') return send({ jsonrpc: '2.0', id: body.id, result: { protocolVersion: '2025-11-25' } });
   assert.equal(body.method, 'tools/call');
   const structuredContent = await call(body.params.name, body.params.arguments);
   send({ jsonrpc: '2.0', id: body.id, result: { structuredContent } });
  } catch (error) {
   send({}, 500);
   throw error;
  }
 });
 await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
 const origin = 'http://127.0.0.1:' + server.address().port;
 t.after(() => { server.closeAllConnections(); server.close(); });
 const businessId = 'fixture', directory = join(root, 'credentials');
 await mkdir(directory, { mode: 0o700 });
 const handle = createHash('sha256').update(JSON.stringify([origin, businessId])).digest('hex');
 await writeFile(join(directory, handle + '.credential'), device, { mode: 0o600 });
 await writeFile(join(root, 'state.json'), JSON.stringify({ origin, businessId, executorId: 'fixture-computer', credentialVersion: 2 }), { mode: 0o600 });
 return { origin, env: { HOME: root, PATH: process.env.PATH, RER_BUSINESS_STATE_DIR: root, RER_BUSINESS_CREDENTIAL_DIR: directory } };
}
