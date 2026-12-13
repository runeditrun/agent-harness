import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createHash, generateKeyPairSync, randomUUID, sign, verify } from 'node:crypto';
import { once } from 'node:events';
import { mkdir, mkdtemp, readFile, realpath, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { businessFixture, rer } from './fixtures/business.mjs';
import { nextWork } from './wakes.mjs';

const model = String.raw`#!/usr/bin/env node
const fs = require('node:fs');
const prompt = fs.readFileSync(0,'utf8');
const path = prompt.match(/passes\/[\w-]+\.plan\.json/)[0];
if (!fs.existsSync('passes/.lock') || process.env.RER_RELEASE_LAUNCHER_READY !== 'no') process.exit(1);
fs.appendFileSync('visits', '.');
if (fs.existsSync('pause')) setInterval(() => {}, 1000);
else fs.writeFileSync(path, JSON.stringify(prompt.includes('managed_domain') ? [{managed_domain:'check'}] : []));
`;

const policy = { schema: 'rer-agent-policy/1', catalogue: 'rer-agent-classes/1', spend: { none: true }, rules: [
 { id: 'company-tools', class: '*', do: 'autonomous' },
 { id: 'payment', class: 'money', do: 'approval', approver: ['role:owner'], wait: 'P1D' },
 { id: 'provider-consent', class: 'gated', do: 'blocked' },
] };

const canonical = value => Array.isArray(value) ? value.map(canonical) :
 value && typeof value === 'object' ? Object.fromEntries(Object.keys(value).sort().map(k => [k, canonical(value[k])])) : value;
function signedDefault(iss, confirmed_at, revision = 7) {
 const { privateKey, publicKey } = generateKeyPairSync('ec', { namedCurve: 'P-256' });
 const document_sha256 = createHash('sha256').update(JSON.stringify(canonical(policy))).digest('hex');
 const fields = { revision, document_sha256, confirmed_by: 'owner', confirmed_at };
 const encode = value => Buffer.from(JSON.stringify(value)).toString('base64url');
 const input = encode({ alg:'ES256', typ:'rer-agent-policy-revision+jwt', kid:'fixture' }) + '.' +
  encode({ v: 1, iss, business: 'fixture', revision, document_sha256, catalogue: policy.catalogue,
   confirmed_by: fields.confirmed_by, confirmed_at, iat: Math.floor(Date.parse(confirmed_at) / 1000) });
 const bytes = sign('sha256', Buffer.from(input), { key:privateKey, dsaEncoding:'ieee-p1363' });
 assert.equal(verify('sha256', Buffer.from(input), { key:publicKey, dsaEncoding:'ieee-p1363' }, bytes), true);
 const signature = input + '.' + bytes.toString('base64url');
 return { policy, revision: { ...fields, signature, verified_default: true }, seq: 2, adoptions: [] };
}

const create = 'cloudflare_dns_create', prove = 'business.domain.prove';
const tools = [
 { name: create, inputSchema: { additionalProperties: false, required: ['grant_id'],
  properties: { grant_id: { type: 'string' }, purpose: { type: 'string', enum: ['proof', 'signing'] } } } },
 { name: prove, inputSchema: { additionalProperties: false, required: ['method'],
  properties: { method: { type: 'string', enum: ['txt','cloudflare'] } } } },
];

test('a paired manager recovers a consumed answer and acts once on a consent-only return across restart',
 { timeout: 60_000 }, async t => {
 const folder = await realpath(await mkdtemp(join(tmpdir(), 'domain-')));
 const path = name => join(folder, name);
 const read = async name => JSON.parse(await readFile(path(name), 'utf8'));
 const write = (name, data) => writeFile(path(name), JSON.stringify(data), { mode: 0o600 });
 const at = new Date().toISOString(), grant = randomUUID(), domain = 'example.test';
 const handover = { sessions: [], wanted: [{ listing: 'orders', reason: 'Track orders' }], hosting: 'managed',
  primary_domain: domain, website: { address: 'https://' + domain, read_by_start: { at, answered: true } },
  grants: [{ id: grant, state: 'approved', gap: null, revoked_at: null, transport: 'managed_proxy',
   executor_id: 'computer', account_id: 'hosting', permissions: ['workers:write'] }],
  hand_off: [{ grant_id: grant, state: 'approved' }], decision_answers: [], fault_answers: [], wake: [] };
 const business = await businessFixture(t, folder, handover);
 const actions = [];
 const signed = signedDefault(business.origin, at);
 let connected = false;
 const recorded = { policy, seq: 1, revision: null, adoptions: [] };
 const reads = () => business.calls.filter(row => row.tool === 'read_policy').length;
 business.tools = tools;
 business.call = (name, args) => {
  if (name === 'read_policy') return { structuredContent: connected ? signed : recorded };
  if (name === prove) {
   assert.deepEqual(args, { method: 'txt' });
   actions.push('txt');
   return { structuredContent: { proof: { proved: true, method: 'txt', domain, checkedAt: new Date().toISOString() } } };
  }
  assert.equal(name, create);
  assert.deepEqual(args, { grant_id: grant, purpose: args.purpose });
  actions.push(args.purpose);
  if (!connected) return { isError: true, structuredContent: { state: 'refused', code: 'business_dns_connect_required' } };
  return { structuredContent: { state: args.purpose === 'proof' ? 'completed' : 'signing_ready' } };
 };
 const harness = fileURLToPath(new URL('..', import.meta.url));
 const env = { HOME: folder, PATH: dirname(process.execPath) + ':/usr/bin:/bin', RER_BUSINESS_STATE_DIR: business.directory };
 await mkdir(path('record'));
 await writeFile(path('claude'), model, { mode: 0o700 });
 await write('starter.json', { folder, harness, node: process.execPath, rer, env, origin: business.origin,
  agent: { kind: 'claude', bin: path('claude') } });
 const dailyAt = Date.now() - 60_000;
 await write('starter-wakes.json', nextWork(handover, {}, null, dailyAt).next);
 let service, exited;
 const start = () => {
  service = spawn(process.execPath, ['--import', new URL('fixtures/short-poll.mjs', import.meta.url).href,
   join(harness, 'starter/main.mjs'), path('starter.json')], { env, stdio: 'inherit' });
  exited = once(service, 'close');
 };
 const stop = async () => {
  service.kill('SIGTERM');
  assert.deepEqual(await exited, [0, null]);
 };
 t.after(async () => {
  if (service?.exitCode === null) await stop();
  await rm(folder, { recursive: true, force: true });
 });
 const until = async check => {
  while (!await check().catch(error => { if (error.code !== 'ENOENT') throw error; })) {
   assert.equal(service.exitCode, null);
   await delay(50, undefined, { signal: t.signal });
  }
 };
 const polls = () => business.calls.filter(row => row.tool === 'read_handover').length;
 const settle = async () => {
  const first = polls();
  await until(async () => polls() >= first + 4);
 };
 const checkpoint = () => read('passes/domain-work.json');
 const visits = async () => (await readFile(path('visits'))).length;
 start();
 await until(async () => (await read('starter-wakes.json')).company);
 await stop();
 // An older pack already completed all ordinary company work and acknowledged the answer.
 handover.wake = [{ reason: 'owner_answer', at }];
 await write('starter-events.json', { seen: { owner_answer: Date.parse(at) }, pending: [] });
 start();
 await until(async () => (await read('starter-wakes.json')).domain);
 assert.equal((await checkpoint()).result, 'business_dns_connect_required');
 assert.deepEqual(actions, ['proof']);
 await settle();
 assert.equal(await visits(), 2);
 await write('pause', true);
 connected = true;
 const cursor = new Date().toISOString();
 handover.wake = [{ reason: 'owner_answer', at: cursor }];
 await until(async () => await visits() === 3);
 await stop();
 assert.deepEqual((await read('starter-events.json')).pending, handover.wake);
 await rm(path('pause'));
 start();
 await until(async () => (await read('starter-events.json')).pending.length === 0);
 const result = await checkpoint();
 assert.equal(result.reason, 'owner_answer');
 assert.equal(result.at, cursor);
 assert.match(result.session, /^manager-/);
 assert.equal(result.result, 'signing_ready');
 assert.equal(JSON.stringify(result).includes(grant), false);
 assert.equal(JSON.stringify(result).includes(domain), false);
 await stop();
 start();
 await settle();
 assert.deepEqual(actions, ['proof', 'proof', 'txt', 'signing']);
 assert.equal(await visits(), 4);
 assert.equal(reads(), 4);
 assert.equal(result.published, true);
 assert.equal(result.proved, true);
 assert.equal(JSON.stringify(result).includes(signed.revision.signature), false);
 assert.equal((await read('starter-wakes.json')).dailyAt, dailyAt);
 assert.deepEqual(await checkpoint(), result);
});
