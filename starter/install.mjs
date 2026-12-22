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

async function walk(root, folder = '', rows = []) {
 const entries = (await readdir(join(root, folder), { withFileTypes: true })).filter(entry => !skipped(entry.name))
  .sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
 for (const entry of entries) {
  const path = folder ? folder + '/' + entry.name : entry.name;
  const info = await lstat(join(root, path));
  if (info.isDirectory()) await walk(root, path, rows);
  else if (info.isFile() || info.isSymbolicLink()) rows.push({ path, info });
 }
 return rows;
}

// Two equal reads, one poll apart, make an identity stable; a read that fails (a pack being replaced or unreadable) is no
// identity. Unchanged metadata reuses the last digest, so a quiet poll reads no file contents.
export function harnessWatch(root) {
 let last = null, seen = null;
 return async () => {
  let id = null;
  try {
   const rows = await walk(root);
   const shape = JSON.stringify(rows.map(({ path, info }) =>
    [path, info.mode, info.size, info.ino, info.mtimeMs, info.ctimeMs]));
   if (last?.shape === shape) ({ id } = last);
   else {
    const hash = createHash('sha256');
    for (const { path, info } of rows) {
     const body = info.isSymbolicLink() ? Buffer.from(await readlink(join(root, path)))
      : await readFile(join(root, path));
     hash.update(JSON.stringify([path, info.isSymbolicLink() ? 'link' : info.mode & 0o100 ? 'exec' : 'file', body.length]));
     hash.update(body);
    }
    id = hash.digest('hex');
    last = { shape, id };
   }
  } catch { last = null; }
  const stable = id !== null && id === seen;
  seen = id;
  return { id, stable };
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
