// Consume the ordinary deployer's completed owner record. A key may already
// exist on disk while an upgrade is pending or after its response was lost.
import { lstat, realpath, readFile } from 'node:fs/promises';
import { basename, dirname, isAbsolute, join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { isDeepStrictEqual } from 'node:util';
import { childEnv } from './processes.mjs';
import { checkedDirectory } from './draft-installer.mjs';
import { privateJson } from './specialist-work.mjs';

export async function installerCustody(config, setup, handover, installation) {
 const { installer, issuer, installationId, origin } = setup;
 const file = installer.stateFile;
 if (!isAbsolute(file) || !isAbsolute(installer.rer)) throw Error();
 const directory = dirname(file);
 await checkedDirectory(dirname(directory));
 await checkedDirectory(directory);
 const owner = await privateJson(file);

 const { accountId, project, worker, environment, receipt, installerKey } = owner;
 if (basename(directory) !== 'deploy' || basename(dirname(directory)) !== '.rer' ||
     typeof environment !== 'string' || !/^[a-zA-Z0-9_-]+$/.test(environment) || basename(file) !== environment + '.json' ||
     owner.kind !== 'rer-deploy-owner-state' || owner.pendingUpload || owner.pendingSecret ||
     !['claimed','kept'].includes(owner.ownerClaim?.outcome) || receipt?.origin !== origin ||
     !installerKey?.kid || installerKey.job !== installer.job) throw Error();
 // Use the paired CLI's home selection in the same environment as the
 // authenticated Business calls, including installations with a default home.
 const env = childEnv(config);
 let stateDirectory = env.RER_BUSINESS_STATE_DIR;
 if (!stateDirectory) {
  const pairedCli = pathToFileURL(await realpath(config.rer));
  const pkg = JSON.parse(await readFile(new URL('../package.json', pairedCli)));
  if (pkg.version === '0.2.134') {
   stateDirectory = join(env.HOME, '.rer', 'business');
  } else {
   const { applyRerHome, rerHome } = await import(new URL('../cli/rer-home.mjs', pairedCli));
   applyRerHome(env, config.folder);
   stateDirectory = env.RER_BUSINESS_STATE_DIR || join(rerHome(env), 'business');
  }
 }
 const manager = await privateJson(join(stateDirectory, 'state.json'));
 const vars = receipt.config?.vars;
 if (vars?.RER_OWNER_CLAIM_APP_ORIGIN !== origin || vars.RER_OWNER_CLAIM_ISSUER !== issuer ||
     vars.RER_OWNER_CLAIM_INSTALLATION_ID !== installationId || config.origin !== issuer || manager.origin !== issuer ||
     installation?.id !== installationId || installation.business_id !== manager.businessId ||
     installation.state?.lifecycle !== 'active' || installation.state.selfHost?.origin !== origin ||
     !installation.state.selfHost.releaseId || !installation.state.selfHost.verifiedAt ||
     !accountId || !manager.businessId || !manager.executorId || manager.revoked || handover.stopped !== false ||
     !handover.grants?.some(g => g.id === installer.businessGrantId && g.state === 'approved' &&
      g.executor_id === manager.executorId && g.account_id === accountId && Array.isArray(g.permissions) && g.permissions.includes('workers:write'))) throw Error();
 const cli = pathToFileURL(await realpath(installer.rer));
 const pkg = JSON.parse(await readFile(new URL('../package.json', cli)));
 if (pkg.name !== '@runeditrun/rer' || pkg.version !== '0.2.199' ||
     cli.href !== new URL('../global/rer.mjs', cli).href || cli.href === pathToFileURL(await realpath(config.rer)).href) throw Error();
 const { hash } = await import(new URL('../modules/deploy-kit/validation.mjs', cli));
 const selector = hash({issuer, business:manager.businessId, executor:manager.executorId, installationId, origin,
  account:accountId, project, worker, environment, job:installer.job});
 if (installerKey.keyFile !== environment + '.installer-' + selector + '.key.json') throw Error();
 const keyFile = join(directory, installerKey.keyFile);
 if ((await lstat(keyFile)).nlink !== 1) throw Error();
 const key = await privateJson(keyFile);
 const {crv, kty, x, y} = key.jwk;
 const ring = JSON.parse(vars.RER_AGENT_INSTALLER_KEYS);
 if (kty !== 'EC' || crv !== 'P-256' || !key.jwk.d || key.kid !== installerKey.kid ||
     !isDeepStrictEqual(ring, { [key.kid]: {crv,kty,x,y} })) throw Error();
 return { keyFile, kid:key.kid, cli:cli.href };
}
