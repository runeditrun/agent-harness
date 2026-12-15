import { randomUUID } from 'node:crypto';
import { once } from 'node:events';
import { mkdir, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { fileCredentialStore } from '@runeditrun/rer/internal/cli/business/credential-file.mjs';
import { deviceCredentialHandle } from '@runeditrun/rer/internal/cli/business/state.mjs';

export const rer = fileURLToPath(import.meta.resolve('@runeditrun/rer/internal/global/rer.mjs'));

// An isolated paired device. The real CLI initializes MCP, calls the tools, and handles 401 and bearer renewal.
// business.report may answer a session.report later (a promise) or with an HTTP status alone ({ httpStatus }).
export async function businessFixture(t, root, handover) {
 const device = randomUUID(), bearer = 'bz_task_' + randomUUID();
 const business = { mode: 'running', calls: [], refusals: [] };
 const server = createServer(async (req, res) => {
  let text = '';
  for await (const chunk of req) text += chunk;
  const { method, params, id, audience } = JSON.parse(text);
  const mint = req.url === '/api/business/executors/token';
  const json = (status, body) => res.writeHead(status, { 'content-type': 'application/json' }).end(JSON.stringify(body));
  if (req.method !== 'POST' || !(mint || req.url === '/api/business/mcp')) return json(404, {});
  if (req.headers.authorization !== 'Bearer ' + (mint ? device : bearer)) return json(403, {});
  if (business.mode === 'disconnected') {
   business.refusals.push(req.url);
   return json(401, {});
  }
  if (mint && audience === 'mcp') return json(200, { access_token: bearer, token_type: 'Bearer', task_id: null,
   audience: origin + '/api/business/mcp', expires_in: 300, expires_at: new Date(Date.now() + 300_000).toISOString() });
  if (method === 'notifications/initialized') return res.writeHead(204).end();
  let result;
  if (method === 'initialize') result = { protocolVersion: params.protocolVersion, capabilities: {} };
  else if (method === 'tools/list' && business.tools) result = { tools: business.tools };
  else if (method === 'tools/call') {
   business.calls.push({ mode: business.mode, tool: params.name });
   if (params.name === 'read_handover') result = { structuredContent: { ...handover, stopped: business.mode === 'stopped' } };
   else if (params.name === 'session.report' && business.report) result = await business.report(params.arguments);
   else if (params.name === 'installations.list') result = { structuredContent: { apps: [] } };
   else if (business.call) result = business.call(params.name, params.arguments);
  }
  if (result?.httpStatus) return json(result.httpStatus, {});
  if (!result) return json(400, {});
  json(200, { jsonrpc: '2.0', id, result });
 });
 server.listen(0, '127.0.0.1');
 await once(server, 'listening');
 t.after(() => new Promise(resolve => server.close(resolve)));
 const origin = 'http://127.0.0.1:' + server.address().port;
 const directory = join(root, 'business');
 const state = { origin, businessId: 'fixture', executorId: 'computer', credentialVersion: 2 };
 await mkdir(directory, { mode: 0o700 });
 await writeFile(join(directory, 'state.json'), JSON.stringify(state), { mode: 0o600 });
 await fileCredentialStore(join(directory, 'credentials')).set(deviceCredentialHandle(state), device);
 return Object.assign(business, { directory, origin });
}
