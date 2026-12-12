// Give the real paired CLI a private test folder and intercept its Business transport.
import { randomUUID } from 'node:crypto';
import { realpathSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

process.env.RER_BUSINESS_STATE_DIR = resolve(process.env.WATCH_FOLDER, 'business');
process.env.RER_BUSINESS_CREDENTIAL_DIR = resolve(process.env.WATCH_FOLDER, 'credentials');
const business = resolve(dirname(realpathSync(process.argv[1])), '../cli/business');
const { deviceCredentialHandle, saveState } = await import(pathToFileURL(resolve(business, 'state.mjs')));
const { fileCredentialStore } = await import(pathToFileURL(resolve(business, 'credential-file.mjs')));
const origin = 'https://business.invalid';
const state = { origin, businessId: 'fixture', executorId: 'computer', credentialVersion: 2 };
await saveState(state);
await fileCredentialStore(process.env.RER_BUSINESS_CREDENTIAL_DIR).set(deviceCredentialHandle(state), randomUUID());
globalThis.fetch = async (url, init) => {
  const { method, id, params } = JSON.parse(init.body);
  if (url === origin + '/api/business/executors/token') return Response.json({
    access_token: 'bz_task_' + randomUUID(), token_type: 'Bearer', task_id: null,
    audience: origin + '/api/business/mcp', expires_in: 300, expires_at: new Date(Date.now() + 300000).toISOString(),
  });
  if (url !== origin + '/api/business/mcp') throw Error('unexpected request');
  if (method === 'notifications/initialized') return new Response(null, { status: 204 });
  const result = method === 'initialize' ? { protocolVersion: params.protocolVersion }
    : { structuredContent: JSON.parse(process.env.WATCH_REPLIES)[params.name] };
  return Response.json({ jsonrpc: '2.0', id, result });
};
