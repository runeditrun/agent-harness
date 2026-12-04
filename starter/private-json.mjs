import { randomUUID } from 'node:crypto';
import { readFile, rename, rm, writeFile } from 'node:fs/promises';

export async function save(path, value) {
 const staged = path + '.' + randomUUID();
 try {
  await writeFile(staged, JSON.stringify(value) + '\n', { flag: 'wx', mode: 0o600 });
  await rename(staged, path);
 } finally { await rm(staged, { force: true }); }
}
export async function read(path) {
 try { return JSON.parse(await readFile(path, 'utf8')); }
 catch (error) { if (error.code === 'ENOENT') return null; throw error; }
}
