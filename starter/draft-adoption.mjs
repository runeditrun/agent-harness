// The protected release selection arms this one job. Selection and replay share
// the manager pass lock with every grant issue and every specialist invocation.
import { randomUUID } from 'node:crypto';
import { link, rename, rm, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { isDeepStrictEqual as equal } from 'node:util';
import { optionalPrivate } from './draft-installer.mjs';
import { privateJson } from './specialist-work.mjs';
import { readAdoptedSeat } from './adoption-native/index.mjs';

const sourceCommit = '60805580328ab155dcee61891bfe6ceb3000df36';
const save = { flag:'wx', mode:0o600, flush:true };

export async function selectAdoptedSeat(config, file, signal) {
 const release = config.happyToHelpRelease;
 const armed = release?.adoption;
 if (armed?.revision !== 1 || typeof armed.installerRer !== 'string' ||
     process.env.RER_STARTER_SETTINGS !== file) throw Error('Manager admission unavailable');
 const directory = join(config.folder,'passes');
 const specialists = config.specialists;
 if (specialists !== undefined && (!specialists || typeof specialists !== 'object' ||
     Array.isArray(specialists) || !Object.keys(specialists).length)) throw Error('Specialist admission held');

 const {accountId, principalId, expiresAt, confirmBusiness} = await readAdoptedSeat(config,file,signal);
 const receiver = {origin:release.origin, issuer:config.origin, installationId:release.installationId,
  accountId, principalId, version:'0.4.67', sourceCommit};
 const setup = {...receiver, installer:{job:'support-drafts',agentId:'company-manager',
  businessGrantId:release.observer.businessGrantId,rer:armed.installerRer,stateFile:release.stateFile}};
 const seat = {...receiver,draftWork:{sourceCommit}};
 const selection = {setup,seat};
 const journal = join(directory,'happytohelp-adoption-selection.json');
 const saved = await optionalPrivate(journal);
 if (saved && !equal(saved,selection)) throw Error('Different seat retained');
 const checkCurrent = async () => {
  if (!(expiresAt > Date.now()) || !equal(config,await privateJson(file))) throw Error('Adoption changed');
 };
 await checkCurrent();
 if (config.nativeDraftSetup !== undefined || specialists?.happytohelp !== undefined) {
  if (!saved || !equal(config.nativeDraftSetup,setup) || !equal(specialists?.happytohelp,seat)) throw Error('Different seat selected');
  return {config,expiresAt,confirmBusiness};
 }
 if (!saved && await optionalPrivate(join(directory,'native-draft-grant.json'))) throw Error('Different grant retained');
 if (!saved && await optionalPrivate(join(directory,'native-draft-installer','request.json'))) throw Error('Installer attempt retained');
 const selected = {...config, nativeDraftSetup:setup, specialists:{...specialists,happytohelp:seat}};
 const temp = file+'.'+randomUUID();
 try {
  await writeFile(temp,JSON.stringify(selected,null,2)+'\n',save);
  if (!saved) {
   const staged = journal+'.'+randomUUID();
   try {
    await writeFile(staged,JSON.stringify(selection)+'\n',save);
    await link(staged,journal);
   } finally { await rm(staged,{force:true}); }
  }
  await checkCurrent();
  await rename(temp,file);
 } finally { await rm(temp,{force:true}); }
 return {config:selected,expiresAt,confirmBusiness};
}
