// The digest of an installed rer package: every regular file under its root, as
// `shasum -a 256` lines sorted by path. A clean install of a published tarball
// reproduces the digest of that tarball's files; any added, changed or linked file
// gives another value.
import { createHash } from 'node:crypto';
import { readdir, readFile } from 'node:fs/promises';
import { join } from 'node:path';

const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');

export async function packageDigest(root) {
 const files = [];
 async function walk(relative) {
  for (const entry of await readdir(join(root, relative), {withFileTypes:true})) {
   const path = relative ? relative + '/' + entry.name : entry.name;
   if (entry.isDirectory()) await walk(path);
   else if (entry.isFile()) files.push(path);
   else throw Error('Installer package holds a link or special file');
  }
 }
 await walk('');
 files.sort((a, b) => Buffer.compare(Buffer.from(a), Buffer.from(b)));
 const lines = await Promise.all(files.map(async path => sha256(await readFile(join(root, path))) + '  ' + path + '\n'));
 return sha256(lines.join(''));
}
