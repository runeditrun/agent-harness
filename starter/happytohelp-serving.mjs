// The published source is embedded at build time. A company deploy may have a
// different checkout SHA. Bind both to the Worker that actually answers.
import { realpath } from 'node:fs/promises';
import { basename, dirname, isAbsolute } from 'node:path';
import { pathToFileURL } from 'node:url';
import { isDeepStrictEqual as equal } from 'node:util';
import { checkedDirectory } from './draft-installer.mjs';
import { publishedRelease, nativeJson } from './native-draft.mjs';
import { call } from './processes.mjs';
import { privateJson } from './specialist-work.mjs';

// `release` is the version and publisher commit the caller expects to serve.
export async function servingRelease(config, signal, release) {
 const { origin, installationId, stateFile } = config.happyToHelpRelease;
 if (typeof installationId !== 'string' || !installationId || new URL(origin).protocol !== 'https:' ||
     new URL(origin).origin !== origin || !isAbsolute(stateFile)) throw Error('Incomplete release selection');
 const directory = dirname(stateFile);
 await checkedDirectory(directory);
 await checkedDirectory(dirname(directory));
 const owner = await privateJson(stateFile);
 const { receipt, environment, worker, accountId } = owner;
 const vars = receipt?.config?.vars;
 if (basename(directory) !== 'deploy' || basename(dirname(directory)) !== '.rer' ||
     !/^[A-Za-z0-9_-]+$/.test(environment ?? '') || basename(stateFile) !== environment + '.json' ||
     owner.kind !== 'rer-deploy-owner-state' || owner.pendingUpload || owner.pendingSecret ||
     !['claimed','kept'].includes(owner.ownerClaim?.outcome) || !accountId || !worker ||
     receipt?.accountId !== accountId || receipt.worker !== worker || receipt.origin !== origin ||
     vars?.RER_OWNER_CLAIM_APP_ORIGIN !== origin || vars.RER_OWNER_CLAIM_ISSUER !== config.origin ||
     vars.RER_OWNER_CLAIM_INSTALLATION_ID !== installationId) throw Error('Unsettled deployment');
 const versionId = receipt.provider?.versionId, sourceSha = receipt.source?.sha, fingerprint = receipt.fingerprint;
 if (typeof versionId !== 'string' || !versionId || !/^[a-f0-9]{40}$/.test(sourceSha) ||
     !/^[a-f0-9]{64}$/.test(fingerprint)) throw Error('Incomplete deployment');
 const json = nativeJson(origin, fetch, signal);
 const health = await json('/health', {}, true);
 if (health.status !== 'ok' || !publishedRelease(release) || health.release?.version !== release.version ||
     health.release.sourceCommit !== release.sourceCommit ||
     health.deployment?.versionId !== versionId || health.deployment.sourceSha !== sourceSha ||
     health.deployment.fingerprint !== fingerprint) throw Error('Different serving deployment');
 return {origin, installationId, sourceSha, versionId, fingerprint};
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
 try {
  const [file, version, sourceCommit] = process.argv.slice(2), config = await privateJson(file);
  if (await realpath(config.folder) !== process.cwd()) throw Error();
  const signal = AbortSignal.timeout(45_000);
  const serving = await servingRelease(config, signal, {version, sourceCommit});
  const {stopped} = await call(config, 'read_handover', [], signal);
  if (stopped !== false || !equal(config, await privateJson(file))) throw Error();
  console.log(JSON.stringify(serving));
 } catch { process.exitCode = 1; }
}
