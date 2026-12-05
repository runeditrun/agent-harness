import { isDeepStrictEqual as equal } from 'node:util';
import { digestJson, recordAttempt } from './spool-installer-files.mjs';

const grantSeconds = 30 * 86400;

// The signed request can have committed even when the TCP connection closes.
// Record its binding before sending. A complete, digest-matched CLI output
// permits verification on restart without repeating issuance.
export async function requestGrant({paths, setup, custody, binding, authorize, signal, scopes}) {
 const {agentGrantCommand} = await import(new URL('../cli/agent-grant.mjs', custody.cli));
 let sent = false;
 async function send(url, options) {
  if (sent || url !== setup.origin + '/api/rer/agent-grants' || options.method !== 'POST') throw Error('Unexpected issuer');
  const current = await authorize();
  if (!equal(current, custody)) throw Error('Manager custody changed');
  const attempt = {binding, at:new Date().toISOString()};
  await recordAttempt(paths.request, attempt, true);
  sent = true;
  const response = await fetch(url, {...options, redirect:'error', credentials:'omit', cache:'no-store', signal});
  if (response.status !== 201 || response.redirected) throw Error('Issuance unconfirmed');
  const body = await response.clone().json();
  if (!body?.grant?.token) throw Error('Missing issued grant');
  await recordAttempt(paths.request, {...attempt, issuedDigest:digestJson(body.grant)});
  return response;
 }
 const result = await agentGrantCommand(['issue','--origin',setup.origin,'--key',custody.keyFile,'--job',setup.installer.job,
  '--scope',scopes.join(' '),'--agent-id',setup.installer.agentId,'--agent-name','Company manager',
  '--expires-in',String(grantSeconds),'--out',paths.issued], { fetch:send, log() {} });
 if (result !== 0 || !sent) throw Error('Issuance unconfirmed');
}
