// Run explicitly with node --test on a host with Codex. Real scheduled runner, CLI, hooks and rer.
// Only the Responses stream and Business server are fixtures. No provider sign-in or external endpoint.
import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { businessFixture, rer } from '../../../starter/fixtures/business.mjs';
import { nextWork } from '../../../starter/wakes.mjs';

test('Codex receives the request with the tool result and the next pass still sees it open', { timeout: 30_000 }, async t => {
 const folder = await mkdtemp(join(tmpdir(), 'owner-update-'));
 t.after(() => rm(folder, { recursive: true, force: true }));
 const handover = { stopped: false, sessions: [], wake: [{ reason: 'new_work', at: new Date().toISOString() }],
  standing_direction: { words: 'Manage bookings.', revision: 1 }, requests: [] };
 const business = await businessFixture(t, folder, handover);
 const request = { id: 'd69eb44b-c75a-43f2-8d16-2443be6d8ea8', asked_at: '2026-12-01T01:20:00.000Z',
  words: 'Solo borradores para el caso 14.', state: 'open' };
 const inputs = [];
 const server = createServer(async (req, res) => {
  let raw = '';
  for await (const part of req) raw += part;
  const { input } = JSON.parse(raw);
  const turn = inputs.push(input);
  // Arrives after the initial prompt, before the tool completes. The tool itself reveals nothing.
  if (turn === 1) handover.requests.push(request);
  const item = turn === 1
   ? { type: 'function_call', id: 'fc_1', call_id: 'call_1', name: 'exec_command', arguments: JSON.stringify({ cmd: 'printf checked' }) }
   : { type: 'message', id: 'msg_1', role: 'assistant', content: [{ type: 'output_text', text: 'done' }] };
  res.writeHead(200, { 'content-type': 'text/event-stream' });
  const event = (type, data) => res.write('event: ' + type + '\ndata: ' + JSON.stringify({ type, ...data }) + '\n\n');
  const id = 'resp_' + turn;
  event('response.created', { response: { id } });
  event('response.output_item.done', { item, output_index: 0 });
  event('response.completed', { response: { id, status: 'completed', output: [item] } });
  res.end();
 });
 server.listen(0, '127.0.0.1');
 await once(server, 'listening');
 t.after(() => new Promise(resolve => server.close(resolve)));

 const bin = join(folder, 'local'), settingsFile = join(folder, 'starter.json');
 await mkdir(join(folder, 'record'));
 await writeFile(bin, `#!/bin/sh
[ "$1" = exec ] || exit 1
shift
exec "$LOCAL_CODEX" exec -c analytics.enabled=false -c 'model_provider="fixture"' \\
 -c 'model_providers.fixture={name="fixture",base_url="http://127.0.0.1:${server.address().port}/v1",wire_api="responses",requires_openai_auth=false}' "$@"
`, { mode: 0o700 });
 const config = { folder, harness: fileURLToPath(new URL('../../../', import.meta.url)), settingsFile, node: process.execPath,
  agent: { kind: 'codex', bin, model: 'gpt-5.4' }, rer, env: { HOME: folder, TMPDIR: folder, PATH: `${dirname(process.execPath)}:/usr/bin:/bin`,
   LOCAL_CODEX: execFileSync('which', ['codex'], { encoding: 'utf8' }).trim(),
   RER_BUSINESS_STATE_DIR: business.directory, RER_BUSINESS_CREDENTIAL_DIR: join(business.directory, 'credentials') } };
 await writeFile(settingsFile, JSON.stringify(config), { mode: 0o600 });
 await writeFile(join(folder, 'starter-wakes.json'), JSON.stringify(nextWork({ ...handover, wake: [] }, {}, null).next));
 const service = spawn(process.execPath, ['--import', join(config.harness, 'starter/fixtures/short-poll.mjs'),
  join(config.harness, 'starter/main.mjs'), settingsFile], { env: config.env, stdio: 'ignore' });
 const exited = once(service, 'close');
 try {
  while (inputs.length < 3 || JSON.parse(await readFile(join(folder, 'starter-events.json'))).pending.length) {
   assert.equal(service.exitCode, null);
   await delay(50, undefined, { signal: t.signal });
  }
 } finally {
  service.kill('SIGTERM');
  assert.deepEqual(await exited, [0, null]);
 }
 assert.ok(business.calls.every(call => ['read_handover', 'installations.list'].includes(call.tool)));
 assert.equal(inputs.length, 3);
 assert.ok(inputs[1].some(row => row.type === 'function_call_output' && row.output.includes('checked')));
 assert.ok(inputs[2].some(row => row.role === 'user' && JSON.stringify(row).includes('request ' + request.id)));
 const visible = inputs.map(input => input.filter(row => JSON.stringify(row).includes(request.words)).map(row => row.role));
 assert.deepEqual(visible, [[], ['developer'], ['user']], 'owner words at start, after the tool, and at next start');
});
