// Invoked after the manager returns and before the runner releases passes/.lock.
// Prints a safe disposition, verified grant IDs and UTC. No grant response enters the model session.
import { AdoptionHold } from './adoption-native/policy.mjs';
import { lstat, realpath } from 'node:fs/promises';
import { join } from 'node:path';
import { isDeepStrictEqual } from 'node:util';
import { currentCustody, releaseTaken, repository } from './draft-installer-authority.mjs';
import { candidateGrant, promote, verifiedIdentity } from './draft-installer-activation.mjs';
import { nativeJson, servedDraftReceiver } from './native-draft.mjs';
import { checkedDirectory, installerBinding, installerGrant, installerStage, matchingSeat, optionalPrivate } from './draft-installer.mjs';
import { privateJson } from './specialist-work.mjs';

const id = /^[a-z0-9][a-z0-9._-]{0,63}$/;
const sha = /^[0-9a-f]{40}$/;

function installerVersion(version) {
 if (typeof version !== 'string' || !/^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/.test(version)) return false;
 const [major, minor, patch] = version.split('.').map(Number);
 return major > 0 || minor > 4 || (minor === 4 && patch >= 67);
}

async function setupGrant() {
 const [file, ...notice] = process.argv.slice(2);
 let config = await privateJson(file);
 const adoption = notice.length === 1 && notice[0] === '--adoption';
 const armed = config.happyToHelpRelease?.adoption !== undefined;
 const passDirectory = join(config.folder,'passes');
 const activeFile = join(passDirectory,'native-draft-grant.json');
 const signal = AbortSignal.timeout(120_000);
 let adoptionAuthority;
 if (adoption) {
  if (!armed) throw Error();
  notice.pop();
  const stage = join(passDirectory,'native-draft-installer');
  if (!await optionalPrivate(activeFile) && await optionalPrivate(join(stage,'request.json')) &&
      !await optionalPrivate(join(stage,'issued.json'))) return 'held: retained issuance needs reconciliation';
  const { selectAdoptedSeat } = await import('./draft-adoption.mjs');
  adoptionAuthority = await selectAdoptedSeat(config,file,signal);
  config = adoptionAuthority.config;
 } else if (armed && !await optionalPrivate(activeFile)) {
  // A held wake owns first issuance, including retries after selecting the seat.
  return;
 }
 const setup = config.nativeDraftSetup;
 if (notice.length && (notice[0] !== repository || !notice[1]?.startsWith('v') || !installerVersion(notice[1].slice(1)))) return;
 if (!setup) return notice.length ? 'held: installer setup unavailable' : undefined;
 const { version, sourceCommit, installer } = setup;
 if (notice.length && !isDeepStrictEqual(notice, [repository, 'v' + version, sourceCommit])) return 'held: different release';
 if (!installerVersion(version) || !sha.test(sourceCommit) ||
     installer?.job !== 'support-drafts' || typeof installer.agentId !== 'string' || !id.test(installer.agentId) ||
     ![installer.stateFile, installer.businessGrantId, installer.rer].every(s => typeof s === 'string' && s.length)) return 'held: installer setup unavailable';
 const company = await realpath(config.folder), directory = join(company, 'passes');
 if (company !== await realpath(process.cwd())) throw Error();
 await checkedDirectory(directory);
 if (!(await lstat(join(directory, '.lock'))).isDirectory()) throw Error();
 if (!await releaseTaken(directory, setup)) return 'held: release not taken';

 let custody;
 const authorize = async () => {
  const checked = await currentCustody(config, file, signal);
  if (custody && !isDeepStrictEqual(custody, checked)) throw Error();
  custody = checked;
 };
 try { await authorize(); } catch { return 'held: manager authorization unavailable'; }
 const json = nativeJson(setup.origin, fetch, signal);
 try { if (!await servedDraftReceiver(setup, json)) return 'held: receiver unavailable'; }
 catch { return 'held: receiver unavailable'; }
 const active = await optionalPrivate(join(directory, 'native-draft-grant.json'));
 if (active && !active.installer) return 'held: existing grant retained';
 const seat = config.specialists?.happytohelp;
 if (seat !== undefined && !matchingSeat(setup, seat)) return 'held: specialist admission differs';
 const binding = installerBinding(setup, custody, seat);
 if (active && active.installer.binding !== binding) return 'held: different installer binding';
 const predecessor = active?.grantId ?? null;
 const stage = await installerStage(directory, predecessor);
 const verify = async grant => {
  await authorize();
  return verifiedIdentity(json, setup, grant);
 };
 const verified = grant => 'verified ' + grant.grantId +
  (grant.installer.predecessor ? ' renewed from ' + grant.installer.predecessor : '') +
  ' (issue attempt ' + grant.installer.attemptedAt + ')';
 let beforeSend = authorize;
 if (active && !stage.attempt && !stage.issued) {
  const identity = await verify(active);
  if (identity.held) return 'held: ' + identity.held;
  // Renew in the final tenth of the verified term, at most three days.
  const window = Math.min(3 * 86400_000, (identity.expiresAt - Date.parse(active.installer.attemptedAt)) / 10);
  if (Date.now() < identity.expiresAt - window) return verified(active);
  // The old bearer must still authenticate immediately before a superseding
  // request. A lost response thereafter has its own predecessor-bound marker.
  beforeSend = async () => {
   const current = await verify(active);
   if (current.held || current.expiresAt <= Date.now()) throw Error();
   await authorize();
   if (current.expiresAt <= Date.now()) throw Error();
  };
 }
 const authorizeIssue = async () => {
  await beforeSend();
  if (!armed) return;
  if (!adoptionAuthority) {
   const { selectAdoptedSeat } = await import('./draft-adoption.mjs');
   adoptionAuthority = await selectAdoptedSeat(config,file,signal);
  }
  // The native issuer rechecks its policy and sponsor at commit. Check the
  // manager's own door after the lease and custody calls, immediately before sending.
  await adoptionAuthority.confirmBusiness();
  if (!(Date.now() < adoptionAuthority.expiresAt)) throw Error('Expired policy');
 };
 const result = await installerGrant({ setup, custody, active, stage, seat, predecessor, authorize:authorizeIssue, signal });
 const time = result.attemptedAt ? ' (issue attempt ' + result.attemptedAt + ')' : '';
 if (result.held) return 'held: ' + result.held + time;
 const retained = candidateGrant(stage, result.issued, setup, binding, predecessor, result.attemptedAt);
 if (!retained) return 'held: issued scope or identity mismatch' + time;
 const identity = await verify(retained);
 if (identity.held) return 'held: ' + identity.held + time;
 retained.installer.expiresAt = identity.expiresAt;
 try { await promote(directory, stage, active, retained, authorize); }
 catch { return 'held: native handoff unavailable' + time; }
 return verified(retained);
}

try {
 const status = await setupGrant();
 if (process.argv[3] === '--adoption' && !status?.startsWith('verified ')) process.exitCode = 78;
 if (status) console.log(new Date().toISOString(), 'HappyToHelp support.drafts.prepare', status);
} catch (error) {
 if (process.argv[3] === '--adoption') process.exitCode = 78;
 const reason = error instanceof AdoptionHold ? error.message : 'private setup unavailable';
 console.log(new Date().toISOString(), 'HappyToHelp support.drafts.prepare held:', reason);
}
