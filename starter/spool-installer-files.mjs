// A flushed request precedes the signed POST. Its reply digest stays in custody
// after the single bearer file moves from the CLI's stage to the active seat.
import { createHash, randomUUID } from 'node:crypto';
import { constants } from 'node:fs';
import { lstat, mkdir, open, rename, rm, writeFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';

export const digest = value => createHash('sha256').update(value).digest('hex');
export const digestJson = value => digest(JSON.stringify(value));

export async function checkedDirectory(file) {
 const stat = await lstat(file);
 if (!stat.isDirectory() || stat.uid !== process.getuid() || (stat.mode & 0o022)) throw Error('Unsafe directory');
}

export async function readPrivate(file) {
 const handle = await open(file, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
 try {
  const stat = await handle.stat();
  if (!stat.isFile() || stat.nlink !== 1 || stat.uid !== process.getuid() || (stat.mode & 0o777) !== 0o600)
   throw Error('Invalid private file');
  return JSON.parse(await handle.readFile('utf8'));
 } finally { await handle.close(); }
}

export async function optionalPrivate(file) {
 try { return await readPrivate(file); }
 catch (error) { if (error.code !== 'ENOENT') throw error; }
}

async function flush(file, flags) {
 const handle = await open(file, flags | constants.O_NOFOLLOW);
 try { await handle.sync(); } finally { await handle.close(); }
}

const flushDirectory = path => flush(path, constants.O_DIRECTORY | constants.O_RDONLY);

export function custodyPaths(directory, seat) {
 const stage = join(directory, seat + '-installer');
 return {directory, stage, request:join(stage, 'request.json'), issued:join(stage, 'issued.json'),
  active:join(directory, seat + '-grant.json')};
}

export async function ensureStage(paths) {
 await mkdir(paths.stage, {recursive:true, mode:0o700});
 await checkedDirectory(paths.stage);
 await flushDirectory(paths.directory);
}

export async function recordAttempt(file, value, exclusive = false) {
 const temp = exclusive ? file : file + '.' + randomUUID();
 try {
  await writeFile(temp, JSON.stringify(value) + '\n', {flag:'wx', mode:0o600, flush:true});
  if (!exclusive) await rename(temp, file);
  await flushDirectory(dirname(file));
 } finally { if (!exclusive) await rm(temp, {force:true}); }
}

export async function activate(paths) {
 await flush(paths.issued, constants.O_RDWR);
 await rename(paths.issued, paths.active);
 await flushDirectory(paths.directory);
 await flushDirectory(paths.stage);
}
