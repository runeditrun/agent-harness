import assert from 'node:assert/strict';
import { randomBytes, randomUUID } from 'node:crypto';
import test from 'node:test';
import { prepareNativeDraft, readNativeDraftWork } from './native-draft.mjs';

const job = 'happytohelp.drafts.prepare';
const scope = 'support.drafts.prepare';

const resource = 'happytohelp://draft-jobs/next';
const qualifiedSource = '60805580328ab155dcee61891bfe6ceb3000df36';

function fixture(read = false) {
 const admission = { origin: 'https://desk.example.test', issuer: 'https://business.example.test',
  installationId: randomUUID(), accountId: randomUUID(), principalId: randomUUID(), clientId: 'support-specialist',
  version: '0.4.67', sourceCommit: qualifiedSource, draftWork: { sourceCommit: qualifiedSource } };
 const grant = { clientId: admission.clientId, origin: admission.origin, grantId: randomUUID(), access_token: randomUUID() };
 const key = randomUUID(), seen = [];
 const reply = { headers: new Headers() };
 const health = { status: 'ok', release: { version: admission.version, sourceCommit: admission.sourceCommit } };
 const discovery = { resource: admission.origin + '/mcp', authorization_servers: [admission.issuer], scopes_supported: [job] };
 const identity = { provider: 'happytohelp', protocol: 'rer-delegation/1', installationId: admission.installationId,
  accountId: admission.accountId, principalId: admission.principalId, grantId: grant.grantId, expiresAt: Date.now() + 60_000,
  scopes: [scope], targets: [`projects/${admission.accountId}/draft-jobs/next`] };
 const decision = { id: randomUUID(), revision: 1, disposition: 'autonomous', classes: [
  { class: 'standard', do: 'autonomous', rule: 'draft', facts: { measure: 1 } },
  { class: 'sensitive', do: 'autonomous', rule: 'support', facts: { measure: 1, kind: 'support-content' } },
 ] };
 const meta = { 'com.runeditrun/decision': decision };
 const delta = { persisted_draft_delta: 1, delivery_delta: 0 };
 const pending = { source_utc: new Date().toISOString(), wake_key: key };
 const result = read ? { _meta: meta, resultType: 'complete', ttlMs: 0, cacheScope: 'private',
  contents: [{ uri: resource, mimeType: 'application/json', text: JSON.stringify({ pending }) }] } :
  { _meta: meta, resultType: 'complete', isError: false, structuredContent: delta,
   content: [{ type: 'text', text: JSON.stringify(delta) }] };
 if (read) decision.classes.pop();
 const request = async (url, options) => {
  const { origin, pathname } = new URL(url);
  assert.equal(origin, admission.origin);
  assert.equal(options.redirect, 'error');
  assert.equal(options.credentials, 'omit');
  assert.equal(options.headers?.Cookie, undefined);
  seen.push(pathname);
  switch (pathname) {
  case '/health':
   assert.equal(options.headers, undefined);
   return Response.json(health);
  case '/.well-known/oauth-protected-resource/mcp':
   assert.equal(options.headers, undefined);
   return Response.json(discovery);
  case '/api/delegation/v1/identity':
   assert.equal(options.headers.Authorization, `Bearer ${grant.access_token}`);
   return Response.json(identity);
  case '/mcp': {
   const rpc = JSON.parse(options.body);
   assert.equal(options.method, 'POST');
   assert.equal(options.headers.Authorization, `Bearer ${grant.access_token}`);
   assert.equal(options.headers['Mcp-Method'], rpc.method);
   assert.equal(options.headers.Origin, admission.origin);
   assert.equal(options.headers['Mcp-Name'], read ? resource : job);
   assert.equal(options.headers['MCP-Protocol-Version'], '2026-07-28');
   assert.equal(options.headers.Accept, 'application/json, text/event-stream');
   assert.equal(options.headers['Content-Type'], 'application/json');
   assert.equal(rpc.jsonrpc, '2.0');
   assert.equal(rpc.method, read ? 'resources/read' : 'tools/call');
   assert.deepEqual(rpc.params, { ...(read ? { uri: resource } : { name: job, arguments: { idempotency_key: key } }),
    _meta: { 'io.modelcontextprotocol/protocolVersion': options.headers['MCP-Protocol-Version'] } });
   const response = Response.json({ jsonrpc: '2.0', id: reply.id ?? rpc.id, result }, { headers: reply.headers });
   return Object.defineProperty(response, 'url', { value: reply.url ?? url });
  }
  default: throw Error('Unexpected request');
  }
 };
 const options = { admission, grant, key, running: async () => true, request };
 return { health, discovery, identity, decision, result, seen, options, pending, reply };
}

test('the specialist transmits only its native grant and opaque key after exact release, issuer, authority and Stop checks', async () => {
 const fresh = fixture();
 assert.deepEqual(await prepareNativeDraft(fresh.options), { persisted_draft_delta: 1, delivery_delta: 0 });
 for (const [change, expected] of [
  [f => { f.options.running = async () => false; }, 0],
  [f => { f.options.grant.origin = 'https://changed.example.test'; }, 0],
  [f => { f.health.release.sourceCommit = randomBytes(20).toString('hex'); }, 1],
  [f => { f.discovery.authorization_servers = []; }, 2],
  [f => { f.identity.installationId = randomUUID(); }, 3],
  [f => { f.identity.principalId = randomUUID(); }, 3],
  [f => { f.identity.scopes.push('support.conversation.read'); }, 3],
  [f => { f.identity.targets.push('another-job'); }, 3],
  [f => { f.identity.expiresAt = Date.now() - 1; }, 3],
  [f => { f.options.running = async () => f.seen.length === 0; }, 3],
  [f => { f.options.beforeCall = async () => false; }, 3],
 ]) {
  const f = fixture();
  change(f);
  assert.equal(await prepareNativeDraft(f.options), null);
  assert.equal(f.seen.length, expected);
 }
});

test('a pending, denied, ambiguous, or overbroad response supplies no completed count', async () => {
 for (const change of [
  f => { f.result.resultType = 'input_required'; },
  f => { f.result._meta['com.runeditrun/error'] = { code: 'agents_paused' }; },
  f => { f.decision.classes.pop(); },
  f => { f.decision.classes[0].do = 'blocked'; },
  f => { f.decision.company_policy = { decision: 'deny', rule: 'no-draft', revision: 'current' }; },
  f => { f.result.content[0].text = JSON.stringify({ persisted_draft_delta: 0, delivery_delta: 0 }); },
  f => { f.result.content.push({ type: 'text', text: 'extra' }); },
  f => { delete f.result.content; },
  f => { f.result.requestState = 'pending'; },
  f => { f.decision.classes[0].facts.unexpected = true; },
  f => { f.decision.company_policy = { decision: 'allow' }; },
  f => { f.result._meta['com.runeditrun/receipt'] = {}; },
  f => { f.result.structuredContent.extra = 'private'; },
  f => { f.result.structuredContent.persisted_draft_delta = true; },
  f => { f.result.structuredContent.delivery_delta = 1; },
  f => { const request = f.options.request; f.options.request = async (...args) => {
   const response = await request(...args);
   if (f.seen.at(-1) === '/mcp') throw Error('Connection lost after write');
   return response;
  }; },
 ]) {
  const f = fixture();
  change(f);
  assert.equal(await prepareNativeDraft(f.options), null);
  assert.equal(f.seen.at(-1), '/mcp');
 }
});

test('a read returns the exact native wake or an explicitly authorized empty queue', async () => {
 const f = installerFixture('autonomous', true);
 assert.deepEqual(await readNativeDraftWork(f.options), { pending: f.pending });
 f.decision.disposition = f.decision.classes[0].do = 'review';
 f.result._meta['com.runeditrun/review'] = { id: randomUUID() };
 f.result.contents[0].text = JSON.stringify({ pending: null });
 assert.deepEqual(await readNativeDraftWork(f.options), { pending: null });

 for (const change of [
  f => { f.result.contents = []; },
  f => { f.result.contents.push(f.result.contents[0]); },
  f => { f.result.contents[0].uri += '/other'; },
  f => { f.result.contents[0].mimeType = 'text/plain'; },
  f => { f.result.contents[0].text = '{'; },
  f => { f.result.contents[0].text = JSON.stringify({ pending: null, private: 'text' }); },
  f => { f.result.contents[0].text = JSON.stringify({ pending: { ...f.pending, extra: true } }); },
  f => { f.result.contents[0].text = JSON.stringify({ pending: { ...f.pending, source_utc: '2026-02-30T00:00:00.000Z' } }); },
  f => { f.result.contents[0].text = JSON.stringify({ pending: { ...f.pending, wake_key: 'A' + f.pending.wake_key.slice(1) } }); },
  f => { f.result.ttlMs = 1; },
  f => { f.result.cacheScope = 'public'; },
  f => { f.result.resultType = 'input_required'; },
  f => { f.result.structuredContent = { pending: null }; },
  f => { f.result._meta['com.runeditrun/approval'] = {}; },
  f => { f.result._meta['com.runeditrun/review'] = { id: randomUUID() }; },
  f => { f.decision.disposition = f.decision.classes[0].do = 'approval'; },
  f => { f.decision.disposition = f.decision.classes[0].do = 'review'; },
  f => { f.decision.classes[0].facts.measure = 2; },
  f => { f.decision.company_policy = { decision: 'hold', rule: 'wait', revision: '1', wait: 'PT1H', approvers: ['sponsor'] }; },
  f => { f.identity.scopes = ['support.conversation.read']; },
  f => { f.options.running = async () => false; },
 ]) {
  const item = installerFixture('autonomous', true);
  change(item);
  assert.equal(await readNativeDraftWork(item.options), null);
 }
});

test('bound work requires the installer grant, a draft release at or after 0.4.67 and its explicit adoption, while older job grants remain usable', async () => {
 const successor = { version: '0.4.68', sourceCommit: randomBytes(20).toString('hex') };
 const serve = (f, release) => {
  Object.assign(f.options.admission, release, { draftWork: { sourceCommit: release.sourceCommit } });
  Object.assign(f.health.release, release);
 };
 for (const read of [true, false]) {
  const call = read ? readNativeDraftWork : prepareNativeDraft;
  for (const release of [null, successor]) {
   const f = installerFixture('autonomous', read);
   if (release) serve(f, release);
   f.options.boundWork = true;
   assert.ok(await call(f.options));
  }
  for (const [change, requests] of [
   [f => { delete f.options.admission.draftWork; }, 0],
   [f => { f.options.admission.draftWork.sourceCommit = randomBytes(20).toString('hex'); }, 0],
   [f => { f.options.admission.sourceCommit = f.options.admission.draftWork.sourceCommit = randomBytes(20).toString('hex'); }, 1],
   // A .66-shaped Worker: an earlier release, or any grant without the installer's key binding.
   [f => { serve(f, { version: '0.4.66', sourceCommit: randomBytes(20).toString('hex') }); }, 0],
   [f => { f.options.admission.version = '0.4.65'; }, 0],
   [f => { f.options.admission.version = '0.4.68-rc1'; }, 0],
   [f => { delete f.options.grant.installer; }, 0],
   // An unsigned build reports no publisher commit.
   [f => { serve(f, successor); f.options.admission.sourceCommit = f.options.admission.draftWork.sourceCommit = null; }, 0],
   [f => { serve(f, successor); f.health.release.sourceCommit = null; }, 1],
   [f => { f.health.release.version = '0.4.68'; }, 1],
  ]) {
   const item = installerFixture('autonomous', read);
   item.options.boundWork = true;
   change(item);
   assert.equal(await call(item.options), null);
   assert.equal(item.seen.length, requests);
  }
 }
 const legacy = fixture();
 delete legacy.options.admission.draftWork;
 legacy.options.admission.sourceCommit = legacy.health.release.sourceCommit = randomBytes(20).toString('hex');
 assert.deepEqual(await prepareNativeDraft(legacy.options), legacy.result.structuredContent);
});

test('approved replay reconciles the native historical decision with the current admission', async () => {
 const f = fixture(), admission = f.options.admission;
 f.decision.disposition = f.decision.classes[1].do = 'approval';
 const original = structuredClone(f.decision);
 original.id = randomUUID();
 const agent = { id: 'edition:' + admission.clientId, name: 'Connected application' };
 const person = { id: admission.principalId, name: 'Sponsor' };
 const receipt = { id: randomUUID(), decision_id: original.id, approval_id: randomUUID(), decision: original,
  prepared_by: { agent, for: person, label: 'Connected application for Sponsor' }, approved_by: [person.id] };
 f.result._meta['com.runeditrun/receipt'] = receipt;
 assert.deepEqual(await prepareNativeDraft(f.options), f.result.structuredContent);
 for (const change of [
  receipt => { receipt.decision_id = randomUUID(); },
  receipt => { receipt.decision.revision++; },
  receipt => { receipt.decision.classes[1].facts.kind = 'other'; },
  receipt => { receipt.decision.company_policy = { decision: 'allow', rule: 'changed', revision: '2' }; },
  receipt => { receipt.approval_id = ''; },
  receipt => { receipt.approved_by = []; },
  receipt => { receipt.prepared_by.for.id = randomUUID(); },
  receipt => { delete receipt.prepared_by.agent.name; },
 ]) {
  const changed = structuredClone(receipt);
  change(changed);
  f.result._meta['com.runeditrun/receipt'] = changed;
  assert.equal(await prepareNativeDraft(f.options), null);
 }
});

test('wire failures do not acknowledge either read or write even when part of the envelope looks successful', async () => {
 for (const read of [true, false]) {
  for (const alter of [
   rpc => Response.json({ ...rpc, error: { code: -32000, message: 'approval_required' } }),
   rpc => Response.json({ ...rpc, id: randomUUID() }),
   rpc => Response.json(rpc, { status: 403 }),
   rpc => new Response(JSON.stringify(rpc), { headers: { 'Content-Type': 'text/plain' } }),
  ]) {
   const f = installerFixture('autonomous', read);
   const request = f.options.request;
   f.options.request = async (url, options) => {
    const response = await request(url, options);
    return new URL(url).pathname === '/mcp' ? alter(await response.json()) : response;
   };
   assert.equal(await (read ? readNativeDraftWork : prepareNativeDraft)(f.options), null);
   assert.equal(f.seen.at(-1), '/mcp');
  }
 }
});

const executionHeader = 'Rer-Execution-Receipt';
const decisionMeta = 'com.runeditrun/decision';
const reviewMeta = 'com.runeditrun/review';
const approvalMeta = 'com.runeditrun/approval';
const receiptMeta = 'com.runeditrun/receipt';

function installerFixture(disposition = 'autonomous', read = false) {
 const f = fixture(read), { admission, grant } = f.options;
 const agentId = 'installer:company-manager';
 grant.clientId = admission.clientId = 'installer-grant:' + grant.grantId;
 grant.installer = { agentId, expiresAt: f.identity.expiresAt, issuerExpiresAt: f.identity.expiresAt };
 Object.assign(f.identity, { agentId, clientId: grant.clientId });
 f.options.firstSend = true;
 if (!read) f.decision.disposition = f.decision.classes[1].do = disposition;
 if (disposition === 'review') f.result._meta[reviewMeta] = { id: randomUUID() };
 const execution = { client_id: grant.clientId, decision_id: f.decision.id, ...f.result.structuredContent };
 const setExecution = value => f.reply.headers.set(executionHeader, JSON.stringify(value));
 setExecution(execution);
 return { ...f, execution, setExecution };
}

function installerApproval() {
 const f = installerFixture('approval');
 const { admission } = f.options;
 const original = structuredClone(f.decision), id = randomUUID(), sponsor = admission.principalId;
 const pending = { resultType: 'input_required', requestState: randomUUID(), _meta: {
  [decisionMeta]: original,
  [approvalMeta]: { id, url: admission.origin + '/agents/approvals/' + id, expires_at: new Date(f.identity.expiresAt).toISOString() },
 } };
 const completed = structuredClone(f.result);
 completed._meta[decisionMeta].id = randomUUID();
 completed._meta[receiptMeta] = { id: randomUUID(), approval_id: id, decision_id: original.id, decision: original,
  approved_by: [sponsor], prepared_by: {
   agent: { id: f.identity.agentId, name: 'Manager' }, for: { id: sponsor, name: 'Owner' }, label: 'Manager for Owner',
  },
 };
 return { ...f, approval: { id, decisionId: original.id }, respond(completion) {
  for (const key of Object.keys(f.result)) delete f.result[key];
  Object.assign(f.result, structuredClone(completion ? completed : pending));
  if (completion) f.setExecution(f.execution);
  else f.reply.headers.delete(executionHeader);
 } };
}

test('fresh installer completions join the current decision and retries keep the original execution', async () => {
 for (const disposition of ['autonomous', 'review']) {
  const f = installerFixture(disposition);
  assert.deepEqual(await prepareNativeDraft(f.options), f.result.structuredContent);
  f.decision.id = randomUUID();
  assert.equal(await prepareNativeDraft(f.options), null);
  f.options.firstSend = false;
  assert.deepEqual(await prepareNativeDraft(f.options), f.result.structuredContent);
  f.reply.headers.delete(executionHeader);
  assert.equal(await prepareNativeDraft(f.options), null);
 }
});

test('installer completions hold on conflicting execution evidence at the native door', async () => {
 for (const [fault, change] of [
  ['malformed header', f => f.reply.headers.set(executionHeader, '{')],
  ['duplicate header', f => f.reply.headers.append(executionHeader, JSON.stringify(f.execution))],
  ['duplicate client member', f => f.reply.headers.set(executionHeader,
   JSON.stringify(f.execution).replace('{', `{"client_id":"installer-grant:${randomUUID()}",`))],
  ['duplicate decision member', f => f.reply.headers.set(executionHeader,
   JSON.stringify(f.execution).replace('{', `{"decision_id":"${randomUUID()}",`))],
  ['other client', f => f.setExecution({ ...f.execution, client_id: 'installer-grant:' + randomUUID() })],
  ['other saved count', f => f.setExecution({ ...f.execution, persisted_draft_delta: 0 })],
  ['unexpected delivery', f => f.setExecution({ ...f.execution, delivery_delta: 1 })],
  ['wrong text count', f => { f.result.content[0].text = JSON.stringify({ persisted_draft_delta: 0, delivery_delta: 0 }); }],
  ['other RPC ID', f => { f.reply.id = randomUUID(); }],
  ['missing response URL', f => { f.reply.url = ''; }],
  ['other response origin', f => { f.reply.url = 'https://other.example.test/mcp'; }],
 ]) {
  const f = installerFixture();
  change(f);
  assert.equal(await prepareNativeDraft(f.options), null, fault);
  assert.equal(f.seen.at(-1), '/mcp');
 }
});

test('an installer joins its observed approval to the authenticated execution on replay', async () => {
 const f = installerApproval();
 f.options.onApproval = approval => { f.options.approval = approval; };
 f.respond(false);
 assert.equal(await prepareNativeDraft(f.options), null);
 assert.deepEqual(f.options.approval, f.approval);

 f.options.firstSend = false;
 f.respond(true);
 assert.deepEqual(await prepareNativeDraft(f.options), f.result.structuredContent);
 assert.deepEqual(f.options.approval, f.approval);
 for (const [fault, change] of [
  ['other execution decision', () => f.setExecution({ ...f.execution, decision_id: randomUUID() })],
  ['missing approval evidence', () => { delete f.result._meta[receiptMeta]; }],
  ['other approval', receipt => { receipt.approval_id = randomUUID(); }],
  ['other original decision', receipt => {
   receipt.decision_id = receipt.decision.id = randomUUID();
   f.setExecution({ ...f.execution, decision_id: receipt.decision_id });
  }],
  ['other agent', receipt => { receipt.prepared_by.agent.id = 'installer:other'; }],
  ['other sponsor', receipt => { receipt.prepared_by.for.id = randomUUID(); }],
  ['other approver', receipt => { receipt.approved_by = [randomUUID()]; }],
 ]) {
  f.respond(true);
  change(f.result._meta[receiptMeta]);
  assert.equal(await prepareNativeDraft(f.options), null, fault);
 }
 f.respond(true);
 for (const prop of ['agentId', 'clientId', 'grantId']) {
  const identity = { ...f.identity };
  delete f.identity[prop];
  assert.equal(await prepareNativeDraft(f.options), null, prop);
  assert.equal(f.seen.at(-1), '/api/delegation/v1/identity');
  Object.assign(f.identity, identity);
 }
});

test('an authenticated approval replay completes after losing the first pending response', async () => {
 const f = installerApproval();
 const stop = new AbortController();
 const request = f.options.request;
 f.options.onApproval = approval => { f.options.approval = approval; };
 f.respond(false);
 assert.equal(await prepareNativeDraft({ ...f.options, signal: stop.signal, request: async (...args) => {
  const response = await request(...args);
  if (f.seen.at(-1) === '/mcp') stop.abort();
  return response;
 } }), null);
 assert.equal(f.seen.at(-1), '/mcp');
 assert.equal(f.options.approval, undefined);

 f.respond(true);
 f.options.firstSend = false;
 assert.deepEqual(await prepareNativeDraft(f.options), f.result.structuredContent);
 assert.equal(f.options.approval, undefined);
});
