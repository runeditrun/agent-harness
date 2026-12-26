import { createHash } from 'node:crypto';
import { lstat, readdir, readFile, readlink } from 'node:fs/promises';
import { join } from 'node:path';

// The installed harness's identity is its content, read the way the sealed starter can read it (its own pack, read only):
// every file's path, executable bit and bytes, and every link's target. A checkout's .git, Finder's .DS_Store,
// node_modules and __pycache__ are not the pack. No git, installer or path: the same pack installed again elsewhere, a
// restart and a launcher upgrade keep it; any installed change to the pack changes it.
export const installReason = 'First management pass on a newly installed harness';
const skipped = name => ['.git', '.DS_Store', 'node_modules', '__pycache__'].includes(name);
const keep = 32;
// An identity is a sha256 hex digest, as harnessWatch makes it; anything else in a record or a read is no identity.
const identity = id => typeof id === 'string' && /^[0-9a-f]{64}$/.test(id);

// Only a setup or ordinary manager session consumes the identity. Read the installed files then, in the same order
// on every machine. A pack that cannot be read (including one being replaced) gives no identity.
export function harnessWatch(root) {
 async function visit(hash, folder = '') {
  for (const name of (await readdir(join(root, folder))).filter(name => !skipped(name)).sort()) {
   const path = folder ? folder + '/' + name : name;
   const file = join(root, path), info = await lstat(file);
   if (info.isDirectory()) await visit(hash, path);
   else if (info.isFile() || info.isSymbolicLink()) {
    const link = info.isSymbolicLink(), body = link ? Buffer.from(await readlink(file)) : await readFile(file);
    hash.update(JSON.stringify([path, link ? 'link' : info.mode & 0o100 ? 'exec' : 'file', body.length]));
    hash.update(body);
   }
  }
 }
 return async () => {
  const hash = createHash('sha256');
  try {
   await visit(hash);
   return { id: hash.digest('hex') };
  } catch { return { id: null }; }
 };
}

// starter-install.json: the identities a manager pass or setup on this company has completed on, newest last. A file that
// is not this shape is unreliable: it wakes nothing until the next completed pass rewrites it.
export async function readInstalls(path) {
 let text;
 try { text = await readFile(path, 'utf8'); }
 catch (error) { if (error.code === 'ENOENT') return { acknowledged: [] }; return { acknowledged: [], unreliable: true }; }
 try {
  const value = JSON.parse(text);
  if (Array.isArray(value?.acknowledged) && value.acknowledged.every(identity)) return { acknowledged: value.acknowledged };
 } catch {}
 return { acknowledged: [], unreliable: true };
}

// A management-ready company (set up, first management done) whose harness has an identity no completed pass here has run
// on. A known one (a restart, a rollback, the same pack again) is not new. A company upgraded from a starter that kept no
// record has none yet, so its first starter with this record is a new installation, once.
export const newInstall = (installs, installed) =>
 identity(installed.id) && !installs.unreliable && !installs.acknowledged.includes(installed.id);

export const acknowledge = (installs, id) => ({
 acknowledged: [...installs.acknowledged.filter(known => known !== id), id].slice(-keep),
});
