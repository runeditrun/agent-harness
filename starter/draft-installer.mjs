// The deploy-held CLI signs each request. A durable marker precedes the POST
// because Base supersedes the last grant even when its response is lost.
import { createHash } from 'node:crypto';
import { lstat, mkdir, unlink, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { privateJson } from './specialist-work.mjs';

export const installerScope = 'happytohelp.drafts.prepare';
export const grantSeconds = 30 * 86400;

const receiverFields = ['origin', 'issuer', 'installationId', 'accountId', 'principalId'];

export function matchingSeat(setup, seat) {
 return seat?.draftWork && receiverFields.every(field => setup[field] === seat[field]) &&
  (seat.clientId === undefined || (typeof seat.clientId === 'string' && seat.clientId.length > 0));
}

export function installerBinding(setup, custody, seat) {
 const { installer } = setup;
 return createHash('sha256').update(JSON.stringify([
  ...receiverFields.map(key => setup[key]), installer.job, installer.agentId, installer.businessGrantId,
  custody.keyFile, custody.kid, seat?.clientId ?? null,
 ])).digest('hex');
}

export async function optionalPrivate(file) {
 try {
  const value = await privateJson(file);
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw Error();
  return value;
 } catch (error) { if (error.code !== 'ENOENT') throw error; }
}

export async function checkedDirectory(path) {
 const stat = await lstat(path);
 if (!stat.isDirectory() || stat.uid !== process.getuid() || stat.mode & 0o022) throw Error();
}

const refusalCodes = new Map([[400, ['job_not_declared', 'grant_request_invalid']],
 [401, ['grant_unauthenticated']], [403, ['scope_not_declared', 'agent_revoked']],
 [409, ['sponsor_changed']], [503, ['sponsor_unavailable']]]);

export async function installerStage(directory, predecessor) {
 const root = join(directory, 'native-draft-installer');
 await mkdir(root, { recursive: true, mode: 0o700 });
 await checkedDirectory(root);
 let stage = root;
 if (predecessor !== null) {
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(predecessor)) throw Error();
  stage = join(root, predecessor);
  await mkdir(stage, { recursive: true, mode: 0o700 });
  await checkedDirectory(stage);
 }
 const request = join(stage, 'request.json'), output = join(stage, 'issued.json');
 return { request, output, attempt: await optionalPrivate(request), issued: await optionalPrivate(output) };
}

export async function installerGrant({ directory, setup, custody, active, stage, seat, predecessor = null, authorize, signal }) {
 if (active && active.grantId !== predecessor) return { held: 'existing grant retained' };
 stage ??= await installerStage(directory, predecessor);
 const binding = installerBinding(setup, custody, seat);
 const { origin, installer } = setup;
 const { job, agentId } = installer;
 const { keyFile, cli } = custody;
 const { attempt, issued, request, output } = stage;
 if (attempt && (attempt.binding !== binding || attempt.predecessor !== predecessor || !Number.isFinite(Date.parse(attempt.at)))) {
  return { held: 'different installer binding' };
 }
 if (issued && !attempt) return { held: 'unattributed staging file' };
 if (attempt) return issued ? { issued, attemptedAt: attempt.at } :
  { held: attempt.verifiedId ? 'verified grant withdrawn' : 'issuance unconfirmed', attemptedAt: attempt.at };

 const { agentGrantCommand } = await import(new URL('../cli/agent-grant.mjs', cli));
 let attemptedAt, refusal;
 async function send(url, options) {
  if (url !== origin + '/api/rer/agent-grants' || options.method !== 'POST' || attemptedAt) throw Error();
  await authorize();
  attemptedAt = new Date().toISOString();
  await writeFile(request, JSON.stringify({ binding, predecessor, at: attemptedAt }), { flag: 'wx', mode: 0o600, flush: true });
  const response = await fetch(url, { ...options, redirect: 'error', credentials: 'omit', cache: 'no-store', signal });
  if (response.status === 201 && !response.redirected) return response;
  const code = (await response.json().catch(() => null))?.code;
  if (!response.redirected && (response.status === 404 || refusalCodes.get(response.status)?.includes(code))) {
   await unlink(request);
   refusal = response.status === 404 ? 'unavailable' : code;
  }
  throw Error();
 }
 try {
  const code = await agentGrantCommand(['issue', '--origin', origin, '--key', keyFile, '--job', job,
   '--scope', installerScope, '--agent-id', agentId, '--agent-name', 'Company manager',
   '--expires-in', String(grantSeconds), '--out', output], { fetch: send, log() {} });
  if (code === 0) return { issued: await privateJson(output), attemptedAt };
 } catch { /* Retain uncertain attempts, including an interrupted output write. */ }
 return { held: refusal ? 'installer refused (' + refusal + ')' : attemptedAt ? 'issuance unconfirmed' : 'installer unavailable', attemptedAt };
}
