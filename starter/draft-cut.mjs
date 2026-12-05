// Only the private admitted pack has this observer. The pass supplies no credential to it.
import { execFile } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';

const exec = promisify(execFile);
const script = fileURLToPath(new URL('./draft-cut.py', import.meta.url));

export async function observeCut(...args) {
 try {
  await exec('/usr/bin/python3', ['-IB', script, ...args], {env:{}, timeout: 5000});
 } catch {
  // Missing observations are unknown. The ordinary disposition, grant and work keep their own result.
 }
}
