import { generateKeyPairSync } from 'node:crypto';
import { readFileSync, realpathSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const [rer] = process.argv.slice(2);
const releaseKit = resolve(dirname(realpathSync(rer)), '../modules/release');
const { anchorSet, envelope, publicEntry, timestamp, validity } = await import(pathToFileURL(resolve(releaseKit, 'signing-key.mjs')));
const { PAYLOAD_TYPE, sha256 } = await import(pathToFileURL(resolve(releaseKit, 'signature.mjs')));
const { repository, tree, notices } = JSON.parse(readFileSync(0, 'utf8'));
const publisher = repository.split('/')[0];
const now = new Date();
const issuedAt = timestamp(now);

async function makeSigner() {
  const { privateKey } = generateKeyPairSync('ed25519');
  const entry = await publicEntry(privateKey, {
    scope: 'rer', publisher, githubOwner: { login: publisher, id: 1 }, issuedAt, ...validity(now),
  });
  return { privateKey, entry };
}

const trusted = await makeSigner();
const untrusted = await makeSigner();
const envelopes = {};
for (const [name, { tag, sha, tagObject, path, document }] of Object.entries(notices)) {
  const signer = name === 'untrusted' ? untrusted : trusted;
  const contents = new Map([
    ['public-source.tar', Buffer.alloc(0)],
    ['publish-check.json', Buffer.from('{"status":"PASS"}')],
    ['release-receipt.json', Buffer.from('{"status":"RELEASED"}')],
    [path, Buffer.from(document)],
  ]);
  const files = await Promise.all([...contents.keys()].sort().map(async path => ({
    path, sha256: await sha256(contents.get(path)), size: contents.get(path).length,
  })));
  envelopes[name] = envelope(signer.privateKey, signer.entry.keyId, PAYLOAD_TYPE, {
    schemaVersion: 1, publisher, project: repository, version: tag.slice(1), tag,
    repository: `https://github.com/${repository}`, publicCommit: sha, publicTree: tree,
    tagObject, files, issuedAt, keyId: signer.entry.keyId,
  });
}

console.log(JSON.stringify({ anchors: anchorSet(trusted.entry, 'rer'), envelopes }));
