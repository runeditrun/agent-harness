import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { isDeepStrictEqual as equal } from 'node:util';
import { nativeJson } from './native-draft.mjs';
import { packageDigest } from './rer-package.mjs';
import { currentCustody } from './spool-installation.mjs';

export const spoolRepository = 'just-every/run-spool';
export const spoolSource = '5dd732de8c60ec6982b69f0d581c01cecf27d5e6';
export const spoolScopes = ['spool:evidence','spool:issues','spool:propose'];
// Public @runeditrun/rer 0.2.202: tag rer-v0.2.202 at 3c7c8d22a43593ec129f20a723bc892568bab3f0, tarball
// SHA-256 1c2a879beba1b077305b0cbd6268a0823d465431055091124b5b3ef57f8cca1d. `files` is the digest of the
// tarball's package files, which a clean npm or launcher install of it reproduces.
export const installerRer = {version:'0.2.202', files:'5e96f9a8fff0bb1361f79105d9efc317db513760e409a415807dc31cc9c72f4f'};
const contract = {tool:'spool', repository:spoolRepository, selection:'spoolInstallerSetup',
 targetSecret:'SPOOL_INSTALLER_PROJECT_ID', checkDeployment};
const nativeId = value => typeof value === 'string' && /^[a-zA-Z0-9._:-]{1,200}$/.test(value);
const httpsOrigin = value => new URL(value).protocol === 'https:' && new URL(value).origin === value;

export function selectedSpoolSetup(config) {
 const setup = config.spoolInstallerSetup;
 const {origin, issuer, installationId, businessId, executorId, principalId, project, installer} = setup;
 if (config.specialists && Object.hasOwn(config.specialists,'spool')) throw Error('Conflicting Spool seat');
 if (setup.version !== '0.7.59' || setup.sourceCommit !== spoolSource || !httpsOrigin(origin) || !httpsOrigin(issuer) ||
     ![installationId,businessId,executorId,principalId,project].every(nativeId) || project.length > 100 ||
     !Number.isSafeInteger(setup.policyRevision) || setup.policyRevision < 1 || !Number.isFinite(Date.parse(setup.observeAfter)) ||
     installer?.job !== 'issue-triage' || !nativeId(installer.businessGrantId) ||
     typeof installer.agentId !== 'string' || !/^[a-z0-9][a-z0-9._-]{0,63}$/.test(installer.agentId) ||
     ![installer.rer,installer.stateFile].every(value => typeof value === 'string' && value.length))
  throw Error('Incomplete Spool installer selection');
 return setup;
}

async function checkDeployment({setup, owner, manager, installation, cli}) {
 const pkg = JSON.parse(await readFile(new URL('../package.json',cli), 'utf8'));
 const observed = installation.state.selfHost.observedDeployment;
 const {receipt} = owner;
 const entry = ['../bin/rer.mjs','../global/rer.mjs'].some(path => cli.href === new URL(path,cli).href);
 if (pkg.name !== '@runeditrun/rer' || pkg.version !== installerRer.version || !entry ||
     await packageDigest(fileURLToPath(new URL('..', cli))) !== installerRer.files || manager.businessId !== setup.businessId ||
     manager.executorId !== setup.executorId || observed?.sourceSha !== setup.sourceCommit ||
     observed.fingerprint !== receipt.fingerprint || observed.versionId !== receipt.provider.versionId)
  throw Error('Spool deployment or executor changed');
}

export async function spoolCustody(config, file, signal) {
 const setup = selectedSpoolSetup(config);
 const custody = await currentCustody(config, file, signal, contract);
 const json = nativeJson(setup.origin, fetch, signal);
 const [health, discovery] = await Promise.all([json('/health'),json('/.well-known/oauth-protected-resource/mcp')]);
 if (health.ok !== true || health.status !== 'ok' || health.buildVersion !== setup.version ||
     health.deployment?.sourceSha !== setup.sourceCommit || health.deployment.fingerprint !== custody.fingerprint ||
     health.deployment.versionId !== custody.versionId || discovery.resource !== setup.origin + '/mcp' ||
     !equal(discovery.authorization_servers,[setup.issuer]) || !Array.isArray(discovery.scopes_supported) ||
     !spoolScopes.every(scope => discovery.scopes_supported.includes(scope))) throw Error('Serving Spool deployment changed');
 return custody;
}
