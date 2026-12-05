// Verify just the site release document the watcher consumes with the paired rer.
import { readFile, realpath } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

try {
  const [settings, anchors, repository, tag, publicCommit, documentPath] = process.argv.slice(2);
  const { rer } = JSON.parse(await readFile(settings, 'utf8'));
  if (typeof rer !== 'string' || !rer.startsWith('/')) throw Error();
  const verifier = resolve(dirname(await realpath(rer)), '../modules/release/signature.mjs');
  const { loadAnchors, verifyRelease } = await import(pathToFileURL(verifier));
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  const { envelope, document } = JSON.parse(Buffer.concat(chunks));
  const bytes = Buffer.from(envelope, 'base64');
  const trust = await loadAnchors(await readFile(anchors), 'production');
  const result = await verifyRelease(bytes, trust, {
    expect: { repository, tag, version: tag.slice(1), publicCommit },
    files: new Map([[documentPath, Buffer.from(document, 'base64')]]),
    checkPaths: path => path === documentPath,
  });
  if (result.verdict !== 'VERIFIED') throw Error();
  const statement = JSON.parse(Buffer.from(JSON.parse(bytes).payload, 'base64'));
  console.log(JSON.stringify({ tagObject: statement.tagObject, tree: statement.publicTree, project: statement.project }));
} catch {
  process.exitCode = 1;
}
