// What a company's own deployment of a tool serves now. The deployer's completed
// owner record names the Worker, and the Worker that answers must report that
// same deployment. A tag, a disposition or a retained packet is not evidence here.
import { basename, dirname, isAbsolute } from 'node:path';
import { pathToFileURL } from 'node:url';
import { checkedDirectory } from './draft-installer.mjs';
import { nativeJson } from './native-draft.mjs';
import { privateJson } from './specialist-work.mjs';

const commit = /^[a-f0-9]{40}$/, digest = /^[a-f0-9]{64}$/, release = /^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/;
const held = code => Object.assign(Error(code), {held:code});

// The settled record `rer deploy` keeps as `.rer/deploy/<environment>.json`.
async function ownerRecord(file) {
 try {
  if (!isAbsolute(file)) throw Error();
  const directory = dirname(file);
  await checkedDirectory(directory);
  await checkedDirectory(dirname(directory));
  const owner = await privateJson(file);
  const { receipt, environment } = owner;
  const origin = receipt?.origin, versionId = receipt?.provider?.versionId, sourceSha = receipt?.source?.sha;
  if (basename(directory) !== 'deploy' || basename(dirname(directory)) !== '.rer' ||
      !/^[A-Za-z0-9_-]+$/.test(environment ?? '') || basename(file) !== environment + '.json' ||
      owner.kind !== 'rer-deploy-owner-state' || owner.pendingUpload || owner.pendingSecret ||
      !['claimed','kept'].includes(owner.ownerClaim?.outcome) || !owner.accountId || !owner.worker ||
      typeof origin !== 'string' || new URL(origin).protocol !== 'https:' || new URL(origin).origin !== origin ||
      typeof versionId !== 'string' || !versionId || !commit.test(sourceSha) || !digest.test(receipt.fingerprint)) throw Error();
  const sourceTree = commit.test(receipt.source.tree) ? receipt.source.tree : null;
  return {origin, sourceSha, sourceTree, versionId, fingerprint:receipt.fingerprint};
 } catch { throw held('record'); }
}

// Returns the release and deployment the Worker serves, or throws with `held` naming what is missing.
export async function servingDeployment(file, request = fetch, signal = AbortSignal.timeout(45_000)) {
 const {sourceTree, ...deployment} = await ownerRecord(file);
 let health;
 try { health = await nativeJson(deployment.origin, request, signal)('/health', {}, true); } catch { throw held('health'); }
 const served = health?.deployment;
 if (health?.status !== 'ok' || served?.versionId !== deployment.versionId || served.sourceSha !== deployment.sourceSha ||
     served.fingerprint !== deployment.fingerprint) throw held('deployment');
 // A build that embeds its publisher's release names it. Any other Worker reports only the
 // revision it was deployed from, which is the publisher's commit when the checkout is unmodified.
 const declared = health.release !== undefined;
 const version = declared ? health.release?.version : health.buildVersion;
 const sourceCommit = declared ? health.release?.sourceCommit : served.sourceSha;
 if (typeof version !== 'string' || !release.test(version) || !commit.test(sourceCommit)) throw held('release');
 return {version, sourceCommit, declared, sourceTree, ...deployment};
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
 try {
  console.log(JSON.stringify(await servingDeployment(process.argv[2])));
 } catch (error) {
  console.log(JSON.stringify({held:typeof error.held === 'string' ? error.held : 'health'}));
  process.exitCode = 1;
 }
}
