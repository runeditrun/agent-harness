// Verify just the site release document the watcher consumes with the paired rer's own verifier.
// An empty anchors path selects the desktop's public keys sent with the envelope and document on stdin (base64).
import { readFile, realpath } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

try {
  const [rer, anchors, repository, tag, publicCommit, documentPath] = process.argv.slice(2);
  if (typeof rer !== 'string' || !rer.startsWith('/')) throw Object.assign(Error(), { code: 'RER_PATH_INVALID' });
  const verifier = resolve(dirname(await realpath(rer)), '../modules/release/signature.mjs');
  const { loadAnchors, verifyRelease } = await import(pathToFileURL(verifier));
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  const { envelope, document, publicKeys } = JSON.parse(Buffer.concat(chunks));
  const bytes = Buffer.from(envelope, 'base64');
  const trust = await loadAnchors(anchors ? await readFile(anchors) : Buffer.from(publicKeys, 'base64'), 'production');
  if (!anchors && trust.schemaVersion !== 2) throw Object.assign(Error(), { code: 'ANCHORS_INVALID' });
  const result = await verifyRelease(bytes, trust, {
    expect: { repository, tag, version: tag.slice(1), publicCommit },
    files: new Map([[documentPath, Buffer.from(document, 'base64')]]),
    checkPaths: path => path === documentPath,
  });
  if (result.verdict !== 'VERIFIED') throw Object.assign(Error(), { code: result.code ?? 'NOT_VERIFIED' });
  const statement = JSON.parse(Buffer.from(JSON.parse(bytes).payload, 'base64'));
  console.log(JSON.stringify({ tagObject: statement.tagObject, tree: statement.publicTree, project: statement.project }));
} catch (error) {
  console.error(/^[A-Z_]+$/.test(error?.code ?? '') ? error.code : 'VERIFIER_UNAVAILABLE');
  process.exitCode = 1;
}
