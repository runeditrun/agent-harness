// A confirmed installer grant belongs to this manager, signer and native seat.
// The release can advance without changing that custody.
import { join } from 'node:path';
import { isDeepStrictEqual } from 'node:util';
import { servingRelease } from './happytohelp-serving.mjs';
import { compatibleDraftWork, draftContract, publishedRelease } from './native-draft.mjs';
import { call } from './processes.mjs';
import { installerCustody } from './draft-installer-custody.mjs';
import { installerBinding, matchingSeat, optionalPrivate } from './draft-installer.mjs';
import { privateJson } from './specialist-work.mjs';

export const repository = 'just-every/run-happytohelp';
// A take alone says which release serves. Draft work also needs the contract the
// runner admitted for that take from the publisher's signed statement.
export async function releaseTaken(directory, setup) {
 const row = (await optionalPrivate(join(directory, 'release-dispositions.json')))?.[
  'happytohelp:' + repository + ':v' + setup.version];
 if (row?.commit === setup.sourceCommit && row.retry_at === null && row.taken === true &&
     row.draft?.contract === draftContract && /^[a-f0-9]{64}$/.test(row.draft.statement) &&
     row.serving?.origin === setup.origin && row.serving.installationId === setup.installationId) return row.serving;
}

// The deployed version names the take. Its row supplies the publisher commit.
export async function takenRelease(directory, release, version) {
 const row = (await optionalPrivate(join(directory, 'release-dispositions.json')))?.['happytohelp:' + repository + ':v' + version];
 const selected = { version, sourceCommit: row?.commit };
 if (!publishedRelease(selected)) return;
 const serving = await releaseTaken(directory, { ...release, ...selected });
 return serving && { ...selected, serving };
}

export async function currentCustody(config, file, signal) {
 const setup = config.nativeDraftSetup, seat = config.specialists?.happytohelp;
 const release = config.happyToHelpRelease;
 if (!matchingSeat(setup, seat) || !compatibleDraftWork(seat) || setup.version !== seat.version ||
     setup.sourceCommit !== seat.sourceCommit || release?.origin !== setup.origin ||
     release.installationId !== setup.installationId || release.stateFile !== setup.installer.stateFile ||
     !isDeepStrictEqual(await privateJson(file), config)) throw Error('Changed manager admission');
 const taken = await releaseTaken(join(config.folder, 'passes'), setup);
 if (!taken) throw Error('Unverified release');
 const handover = await call(config, 'read_handover', [], signal);
 if (handover?.stopped !== false) throw Error('Manager stopped');
 if (!isDeepStrictEqual(taken, await servingRelease(config, signal, setup))) throw Error('Changed serving deployment');
 const { installation } = await call(config, 'installation.status',
  ['--args', JSON.stringify({installation_id: setup.installationId})], signal);
 return installerCustody(config, setup, handover, installation);
}

// Both specialist entries hold the ordinary pass lock. A change of configured client breaks
// the saved installer binding. Only the original admitted bound-work seat can
// acquire the client assigned to the manager during native verification.
export function specialistGrant(config, file, grant, running, signal) {
 const seat = config.specialists?.happytohelp;
 if (!grant.installer) return { admission: seat, running };
 const setup = config.nativeDraftSetup;
 if (!setup || !matchingSeat(setup, seat) || grant.origin !== setup.origin ||
     grant.clientId !== 'installer-grant:' + grant.grantId || grant.installer.agentId !== 'installer:' + setup.installer.agentId) return null;
 return {
  admission: { ...seat, clientId: grant.clientId },
  running: async () => grant.installer.expiresAt > Date.now() &&
   installerBinding(setup, await currentCustody(config, file, signal), seat) === grant.installer.binding,
 };
}
