import { constants } from 'node:fs';
import { open, rename } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';

export const identifier = value => typeof value === 'string' && /^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,199}$/.test(value);

function validAct(act) {
 if (!act || Object.keys(act).some(key => !['tool', 'resourceId', 'address'].includes(key)) ||
     typeof act.tool !== 'string' || !act.tool.trim() || act.tool !== act.tool.trim() || act.tool.length > 100 ||
     /[\x00-\x1f\x7f]/.test(act.tool) || !identifier(act.resourceId)) return false;
 if (act.address === undefined) return true;
 if (typeof act.address !== 'string' || act.address.length > 512 || !act.address.startsWith('https://') ||
     /[\s\\?#]/.test(act.address) || !URL.canParse(act.address)) return false;
 const url = new URL(act.address);
 return !url.username && !url.password;
}

export async function readActs(path) {
 const file = await open(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
 try {
  const info = await file.stat();
  if (!info.isFile() || info.uid !== process.getuid() || (info.mode & 0o077) || info.size > 32768) throw Error('Invalid specialist result file.');
  const result = JSON.parse(await file.readFile('utf8'));
  if (!result || Object.keys(result).length !== 1 || !Array.isArray(result.acts) || result.acts.length > 8 ||
      !result.acts.every(validAct)) throw Error('Invalid specialist acts.');
  return result.acts;
 } finally { await file.close(); }
}

// run-pass commits the result under the pass lock only after the model exits successfully.
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
 const [, , staged, destination] = process.argv;
 try { await readActs(staged); await rename(staged, destination); }
 catch { console.error('The specialist did not leave a valid handling result.'); process.exitCode = 1; }
}
