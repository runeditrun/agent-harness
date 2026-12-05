import { realpath } from 'node:fs/promises';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { isDeepStrictEqual as equal } from 'node:util';
import { privateJson } from './specialist-work.mjs';
import { selectedSpoolSetup, spoolCustody, spoolRepository, spoolScopes } from './spool-installer-custody.mjs';
import { verifySpoolGrant } from './spool-installer-door.mjs';
import { activate, checkedDirectory, custodyPaths, digestJson, ensureStage, optionalPrivate, recordAttempt } from './spool-installer-files.mjs';
import { requestGrant } from './spool-installer-issue.mjs';

function locations(folder) {
 const paths = custodyPaths(join(folder,'passes'), 'spool-issue-triage');
 // The consumed mint survives loss of the stage or removal of the bearer.
 return {...paths, consumed:join(paths.directory,'spool-issue-triage-mint.json')};
}

async function readSeat(paths) {
 const [consumed,request,issued,active] = await Promise.all(
  [paths.consumed,paths.request,paths.issued,paths.active].map(optionalPrivate));
 return {consumed,request,issued,active};
}

function matched(seat, binding, grant) {
 return grant && seat.consumed?.binding === binding && seat.request?.binding === binding &&
  Number.isFinite(Date.parse(seat.request.at)) && seat.request.issuedDigest === digestJson(grant);
}

async function verifiedActive(paths, setup, binding, signal) {
 const seat = await readSeat(paths);
 const grant = seat.active;
 if (seat.issued !== undefined || !matched(seat,binding,grant) || seat.request.verifiedId !== grant.id)
  throw Error('Active Spool custody unavailable');
 const door = await verifySpoolGrant(setup,grant,signal);
 if (!equal(seat,await readSeat(paths))) throw Error('Spool custody changed');
 return {grant,door};
}

// Ordinary observation, execution and replay only resolve an existing seat.
export async function resolveSpoolGrant(config, file, signal) {
 const paths = locations(config.folder);
 await Promise.all([checkedDirectory(paths.directory),checkedDirectory(paths.stage),checkedDirectory(join(paths.directory,'.lock'))]);
 const setup = selectedSpoolSetup(config);
 const custody = await spoolCustody(config,file,signal);
 return verifiedActive(paths,setup,digestJson([setup,custody]),signal);
}

export async function setupSpoolInstaller(file, notice = []) {
 const config = await privateJson(file);
 if (!config.spoolInstallerSetup || (notice.length && notice[0] !== spoolRepository)) return;
 const setup = selectedSpoolSetup(config);
 if (notice.length && !equal(notice,[spoolRepository,'v' + setup.version,setup.sourceCommit])) return 'held: different release';
 if (await realpath(process.cwd()) !== await realpath(config.folder)) return 'held: outside manager folder';
 const paths = locations(config.folder);
 await Promise.all([checkedDirectory(paths.directory),checkedDirectory(join(paths.directory,'.lock'))]);
 const signal = AbortSignal.timeout(45_000);
 const authorize = () => spoolCustody(config,file,signal);
 let custody;
 try { custody = await authorize(); } catch { return 'held: release or manager authority unavailable'; }
 const binding = digestJson([setup,custody]);
 await ensureStage(paths);
 let seat = await readSeat(paths);
 if (seat.active !== undefined) {
  try { await verifiedActive(paths,setup,binding,signal); }
  catch { return 'held: active custody or native admission unavailable'; }
  return 'verified ' + seat.active.id;
 }
 if (Object.values(seat).every(value => value === undefined)) {
  try {
   await recordAttempt(paths.consumed,{binding},true);
   await requestGrant({paths,setup,custody,binding,authorize,signal,scopes:spoolScopes});
  } catch { return 'held: issuance unconfirmed'; }
  seat = await readSeat(paths);
 }
 const grant = seat.issued;
 if (!matched(seat,binding,grant) || (seat.request.verifiedId !== undefined && seat.request.verifiedId !== grant.id))
  return 'held: issuance unconfirmed';
 try { await verifySpoolGrant(setup,grant,signal); }
 catch { return 'held: issued grant awaits signed policy or native verification'; }
 if (!equal(custody,await authorize()) || !equal(seat,await readSeat(paths)) ||
     Date.parse(grant.expires_at) <= Date.now()) return 'held: installer custody changed';
 await recordAttempt(paths.request,{...seat.request,verifiedId:grant.id});
 await activate(paths);
 return 'verified ' + grant.id;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
 try {
  const [file,...notice] = process.argv.slice(2);
  const result = await setupSpoolInstaller(file,notice);
  if (result) console.log(new Date().toISOString(),'Spool issue-triage',result);
 } catch { console.log(new Date().toISOString(),'Spool issue-triage held: private setup unavailable'); }
}
