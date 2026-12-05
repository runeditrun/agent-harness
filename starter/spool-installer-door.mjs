// Authenticate the one-time installer receipt through its own native MCP door.
// Only the observer's issue reads and its revision-bound acknowledgement escape.
import { isDeepStrictEqual as equal } from 'node:util';
import { nativeJson } from './native-draft.mjs';
import { nativeSpecialistMethods, specialistRpc } from './paired-specialist.mjs';

import { spoolSource, spoolScopes } from './spool-installer-custody.mjs';

const issueReads = ['spool.issues.list', 'spool.issues.read', 'spool.issues.search'];
const operation = 'spool.issues.update';
const contract = {
 scopes: spoolScopes, reads: [...issueReads, 'spool.projects.list', 'spool.credentials.list'],
 write: operation, classes: ['standard', 'live'],
};
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const exactScopes = values => Array.isArray(values) && values.length === spoolScopes.length &&
 spoolScopes.every(value => values.includes(value));

function checkReceipt(setup, grant) {
 const row = grant?.credential;
 if (setup.version !== '0.7.59' || setup.sourceCommit !== spoolSource ||
     !Number.isSafeInteger(setup.policyRevision) || setup.policyRevision < 1 ||
     !uuid.test(grant?.id) || !/^rerg_[0-9a-f]{64}$/.test(grant.token) ||
     grant.origin !== setup.origin || grant.installationId !== setup.installationId ||
     grant.version !== setup.version || grant.sourceCommit !== setup.sourceCommit ||
     grant.job !== 'issue-triage' || !exactScopes(grant.scopes) ||
     grant.agent?.id !== 'installer:' + setup.installer.agentId || grant.agent.name !== 'Company manager' ||
     grant.sponsor?.id !== setup.principalId || row?.issuerId !== setup.principalId || row.issuer !== setup.issuer ||
     !Number.isSafeInteger(row.issuerVersion) || row.issuerVersion < 0 ||
     row.id !== grant.id || row.hash !== 'installer:' + grant.id || row.revokedAt !== null ||
     row.version !== grant.version || row.sourceCommit !== grant.sourceCommit || row.kind !== 'agent' ||
     row.agentId !== grant.agent.id || row.name !== grant.agent.name || row.job !== grant.job || !exactScopes(row.scopes) ||
     row.projectId !== setup.project || row.installationId !== setup.installationId || row.origin !== setup.origin ||
     !Number.isSafeInteger(row.createdAt) || !Number.isSafeInteger(row.expiresAt) ||
     Date.parse(grant.issued_at) !== row.createdAt || Date.parse(grant.expires_at) !== row.expiresAt ||
     row.createdAt > Date.now() + 30_000 || row.expiresAt <= Date.now() || row.expiresAt <= row.createdAt ||
     row.expiresAt - row.createdAt > 30 * 86400_000) throw Error('Unexpected Spool installer grant');
}

export async function verifySpoolGrant(setup, grant, signal) {
 checkReceipt(setup, grant);
 const project = setup.project, json = nativeJson(setup.origin, fetch, signal);
 // The pinned Worker authenticates even initialize against a current signed
 // policy, including its pause and revocations, before it accepts a tool call.
 const rpc = specialistRpc(json, setup.origin, grant.token), protocolVersion = '2025-11-25';
 const hello = await rpc('initialize', { protocolVersion, capabilities: {}, clientInfo: {name:'company-manager',version:'1'} });
 if (hello.protocolVersion !== protocolVersion || !hello.capabilities?.tools) throw Error('Installer door unavailable');
 const methods = await nativeSpecialistMethods(rpc, setup.policyRevision, contract);
 const projects = await methods.read('spool.projects.list', {});
 if (!Array.isArray(projects.items) || projects.items.length !== 1 || projects.items[0]?.id !== project)
  throw Error('Spool project differs');
 const credentials = await methods.read('spool.credentials.list', {project});
 if (!equal(credentials.items, [grant.credential])) throw Error('Spool credential differs');
 return {
  read(name, args) {
   if (!issueReads.includes(name) || args?.project !== project) throw Error('Outside Spool evidence seat');
   return methods.read(name, args);
  },
  write(name, args) {
   if (name !== operation || !equal(Object.keys(args).sort(), ['idempotency_key','issue','project','revision','state']) ||
       args.project !== project || args.state !== 'acknowledged' || typeof args.issue !== 'string' || !args.issue.length ||
       !Number.isSafeInteger(args.revision) || args.revision < 0 || !uuid.test(args.idempotency_key)) throw Error('Outside Spool triage seat');
   return methods.write(name, args);
  },
 };
}
