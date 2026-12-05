import { lstat, readFile, realpath } from 'node:fs/promises';
import { isAbsolute, join } from 'node:path';
import { isDeepStrictEqual as equal } from 'node:util';
import { checkedDirectory } from '../draft-installer.mjs';
import { releaseTaken } from '../draft-installer-authority.mjs';
import { servingRelease } from '../happytohelp-serving.mjs';
import { call } from '../processes.mjs';
import { privateJson } from '../specialist-work.mjs';

const version = '0.4.67';
const sourceCommit = '60805580328ab155dcee61891bfe6ceb3000df36';
const email = value => typeof value === 'string' && value.trim().toLowerCase();
const uuid = /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/;
const account = /^[a-f0-9]{32}$/;

export async function managerLock(company, file) {
 const lock = join(company, 'passes', '.lock'), marker = join(lock, 'manager');
 if (process.env.RER_STARTER_SETTINGS !== file || process.env.RER_SPECIALIST_WORK ||
     file !== join(company, 'creds/rer-business/starter.json') || await realpath(company) !== process.cwd()) throw Error();
 await checkedDirectory(lock);
 const stat = await lstat(marker, { bigint: true });
 const pid = (await readFile(marker, 'utf8')).trim();
 if (!stat.isFile() || stat.nlink !== 1n || stat.uid !== BigInt(process.getuid()) || stat.mode & 0o077n ||
     !/^[1-9]\d*$/.test(pid) || pid !== process.env.MANAGER_RUNNER_PID) throw Error();
 const dir = await lstat(lock, { bigint: true });
 return [dir.dev, dir.ino, stat.ino, stat.ctimeNs].map(String).join(':');
}

export async function adoptionContext(config, signal) {
 const { folder, origin: issuer, happyToHelpRelease: release } = config;
 const { origin, installationId, stateFile, observer } = release;
 const grantId = observer?.businessGrantId;
 const stateDir = config.env?.RER_BUSINESS_STATE_DIR;
 if (!grantId || !stateDir || !isAbsolute(stateDir) || !isAbsolute(stateFile)) throw Error();
 const managerFile = join(stateDir, 'state.json');
 if (![managerFile, stateFile].every(path => path.startsWith(folder + '/')) ||
     await realpath(managerFile) !== managerFile || await realpath(stateFile) !== stateFile) throw Error();
 const [manager, owner, taken] = await Promise.all([
  privateJson(managerFile), privateJson(stateFile), releaseTaken(join(folder, 'passes'), { ...release, version, sourceCommit }),
 ]);
 if (!taken || manager.revoked || manager.joinService || manager.origin !== issuer ||
     typeof manager.businessId !== 'string' || !manager.businessId || typeof manager.executorId !== 'string' || !manager.executorId) throw Error();
 const { receipt, accountId } = owner, vars = receipt?.config?.vars;
 const d1 = receipt?.resources?.d1?.filter(item => item.binding === 'DB');
 if (owner.project !== 'just-every/happytohelp' || owner.environment !== 'production' ||
     !account.test(accountId) || receipt?.source?.version !== version || d1?.length !== 1 || !uuid.test(d1[0].id) ||
     !d1[0].name || !Object.hasOwn(owner.owned?.d1 ?? {}, d1[0].name) ||
     owner.owned.d1[d1[0].name]?.id !== d1[0].id || vars?.APP_ORIGIN !== origin) throw Error();
 const trust = JSON.parse(vars.RER_BUSINESS_TRUST);
 if (trust?.v !== 1 || trust.issuer !== issuer || trust.audience !== origin || trust.subject !== installationId ||
     !trust.keys || !Object.keys(trust.keys).length || !equal(trust.keys, JSON.parse(vars.RER_OWNER_CLAIM_PUBLIC_KEYS))) throw Error();
 const [handover, { installation }, serving] = await Promise.all([
  call(config, 'read_handover', [], signal),
  call(config, 'installation.status', ['--args', JSON.stringify({ installation_id: installationId })], signal),
  servingRelease(config, signal),
 ]);
 const approved = current => current?.grants?.filter(grant => grant.id === grantId && grant.state === 'approved' &&
  grant.executor_id === manager.executorId && grant.account_id === accountId && Array.isArray(grant.permissions) &&
  grant.permissions.includes('workers:write') && grant.permissions.some(permission => permission === 'd1:read' || permission === 'd1:write'))?.length === 1;
 const host = installation?.state?.selfHost, observed = host?.observedDeployment;
 const ownerEmail = email(handover?.owner_email);
 if (handover?.stopped !== false || !approved(handover) || !ownerEmail ||
     !/^[^\s@<>]+@[^\s@<>]+$/.test(ownerEmail) || email(host?.expectedOwnerEmail) !== ownerEmail ||
     (trust.email !== undefined && email(trust.email) !== ownerEmail) ||
     installation?.id !== installationId || installation.business_id !== manager.businessId ||
     installation.state?.lifecycle !== 'active' || host?.origin !== origin || !host.releaseId ||
     !Number.isFinite(Date.parse(host.verifiedAt)) || !equal(taken, serving) ||
     observed?.sourceSha !== serving.sourceSha || observed.versionId !== serving.versionId ||
     observed.fingerprint !== serving.fingerprint) throw Error();
 return {
  native: { issuer, origin, installationId, accountId, databaseId: d1[0].id, grantId, ownerEmail,
   businessId: manager.businessId, keys: trust.keys },
  confirmBusiness: async () => {
   const current = await call(config, 'read_handover', [], signal);
   if (current?.stopped !== false || email(current.owner_email) !== ownerEmail || !approved(current)) throw Error();
  },
  unchanged: async () => equal(manager, await privateJson(managerFile)) && equal(owner, await privateJson(stateFile)) &&
   equal(taken, await releaseTaken(join(folder, 'passes'), { ...release, version, sourceCommit })),
 };
}
