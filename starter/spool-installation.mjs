// Match the completed deploying manager's receipt, key selector and live paired
// permission. Key derivation follows the deployer's own installer-key contract.
import { createECDH, createHash } from 'node:crypto';
import { readFile, realpath } from 'node:fs/promises';
import { basename, dirname, isAbsolute, join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { isDeepStrictEqual as equal } from 'node:util';
import { call, childEnv } from './processes.mjs';
import { privateJson } from './specialist-work.mjs';
import { checkedDirectory, readPrivate } from './spool-installer-files.mjs';

async function checkReleaseTake(directory, setup, {tool, repository}) {
 const [notice, dispositions] = await Promise.all([
  privateJson(join(directory, tool + '-verified-release.json')),
  privateJson(join(directory, 'release-dispositions.json')),
 ]);
 const tag = 'v' + setup.version;
 const row = dispositions[tool + ':' + repository + ':' + tag];
 const runPrefix = 'https://github.com/' + repository + '/actions/runs/';
 if (notice.repository !== repository || notice.tag !== tag || notice.commit !== setup.sourceCommit ||
     typeof notice.run_url !== 'string' || !notice.run_url.startsWith(runPrefix) || !/^[1-9][0-9]*$/.test(notice.run_url.slice(runPrefix.length)) ||
     row?.commit !== setup.sourceCommit || row.retry_at !== null || row.taken !== true) throw Error('Unverified release take');
}

async function pairedManager(config) {
 const env = childEnv(config);
 const pairedCli = pathToFileURL(await realpath(config.rer));
 if (env.RER_BUSINESS_STATE_DIR) return privateJson(join(env.RER_BUSINESS_STATE_DIR, 'state.json'));
 const pkg = JSON.parse(await readFile(new URL('../package.json', pairedCli), 'utf8'));
 if (pkg.version === '0.2.134') return privateJson(join(env.HOME, '.rer', 'business', 'state.json'));
 const { applyRerHome, rerHome } = await import(new URL('../cli/rer-home.mjs', pairedCli));
 applyRerHome(env, config.folder);
 return privateJson(join(env.RER_BUSINESS_STATE_DIR || join(rerHome(env), 'business'), 'state.json'));
}

async function deployedKey(file, installerKey, cli, authority, vars) {
 const directory = dirname(file);
 const { hash } = await import(new URL('../modules/deploy-kit/validation.mjs', cli));
 const name = authority.environment + '.installer-' + hash(authority) + '.key.json';
 if (installerKey?.job !== authority.job || installerKey.keyFile !== name) throw Error('Signer binding changed');
 const keyFile = join(directory, name);
 const {kid, jwk} = await readPrivate(keyFile);
 const ec = createECDH('prime256v1');
 ec.setPrivateKey(Buffer.from(jwk.d, 'base64url'));
 const point = ec.getPublicKey();
 const pub = {crv:'P-256', kty:'EC', x:point.subarray(1,33).toString('base64url'), y:point.subarray(33).toString('base64url')};
 if (kid !== installerKey.kid || kid !== createHash('sha256').update(JSON.stringify(pub)).digest('base64url').slice(0,22) ||
     !Object.entries(pub).every(([field, value]) => jwk[field] === value) ||
     !equal(JSON.parse(vars.RER_AGENT_INSTALLER_KEYS), {[kid]:pub})) throw Error('Signer ring changed');
 return {keyFile, kid};
}

export async function currentCustody(config, file, signal, contract) {
 const saved = await privateJson(file);
 // main.mjs adds only its private settings path to the on-disk configuration.
 if (!equal(config, saved) && !equal(config, {...saved, settingsFile:await realpath(file)})) throw Error('Manager settings changed');
 const setup = config[contract.selection];
 const {issuer, origin, installationId, installer} = setup;
 const state = installer.stateFile;
 if (!isAbsolute(state) || !isAbsolute(installer.rer)) throw Error('Incomplete deployment location');
 const directory = dirname(state);
 await Promise.all([checkedDirectory(dirname(directory)), checkedDirectory(directory),
  checkReleaseTake(join(config.folder, 'passes'), setup, contract)]);
 const [owner, manager, handover, {installation}] = await Promise.all([
  readPrivate(state), pairedManager(config), call(config, 'read_handover', [], signal),
  call(config, 'installation.status', ['--args',JSON.stringify({installation_id:installationId})], signal),
 ]);
 const {accountId, project, worker, environment, receipt, installerKey} = owner;
 const vars = receipt?.config?.vars;
 if (basename(directory) !== 'deploy' || basename(dirname(directory)) !== '.rer' ||
     typeof environment !== 'string' || !/^[a-zA-Z0-9_-]+$/.test(environment) || basename(state) !== environment + '.json' ||
     owner.kind !== 'rer-deploy-owner-state' || owner.pendingUpload || owner.pendingSecret ||
     !['claimed','kept'].includes(owner.ownerClaim?.outcome) || !accountId || !project || !worker ||
     receipt?.origin !== origin || receipt.accountId !== accountId || receipt.worker !== worker ||
     receipt.source?.sha !== setup.sourceCommit || receipt.source.version !== setup.version ||
     !/^[a-f0-9]{64}$/.test(receipt.fingerprint) || !receipt.provider?.versionId ||
     !receipt.secrets?.includes(contract.targetSecret) ||
     vars?.RER_OWNER_CLAIM_APP_ORIGIN !== origin || vars.RER_OWNER_CLAIM_ISSUER !== issuer ||
     vars.RER_OWNER_CLAIM_INSTALLATION_ID !== installationId || config.origin !== issuer || manager.origin !== issuer ||
     !manager.businessId || !manager.executorId || manager.revoked || handover?.stopped !== false ||
     installation?.id !== installationId || installation.business_id !== manager.businessId ||
     installation.state?.lifecycle !== 'active' || installation.state.selfHost?.origin !== origin ||
     !installation.state.selfHost.releaseId || !Number.isFinite(Date.parse(installation.state.selfHost.verifiedAt)) ||
     !handover.grants?.some(g => g.id === installer.businessGrantId && g.state === 'approved' &&
      g.executor_id === manager.executorId && g.account_id === accountId && Array.isArray(g.permissions) && g.permissions.includes('workers:write')))
  throw Error('Deployment authority unavailable');
 const authority = {issuer, business:manager.businessId, executor:manager.executorId, installationId,
  origin, account:accountId, project, worker, environment, job:installer.job};
 const cli = pathToFileURL(await realpath(installer.rer));
 await contract.checkDeployment({setup, owner, manager, installation, cli});
 return {...await deployedKey(state, installerKey, cli, authority, vars), cli:cli.href,
  releaseId:installation.state.selfHost.releaseId, fingerprint:receipt.fingerprint, versionId:receipt.provider.versionId};
}
