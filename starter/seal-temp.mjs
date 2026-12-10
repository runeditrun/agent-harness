import { lstat, mkdir } from 'node:fs/promises';

// A sealed starter's temp folder (seal.py: the company's TMPDIR and its sockets' folder). A clean-up outside the seal can
// remove it while the starter waits, and every pass would then fail. Made again here, private as seal.py makes it; false
// when it cannot be (its parent went too, or something else now has its name): the service then starts seal.py again.
export async function keepSealTemp(env = process.env) {
 if (env.STARTER_SEALED !== '1') return true;
 const folder = env.CLAUDE_CODE_TMPDIR;
 try {
  await mkdir(folder, { mode: 0o700 });
  console.log(`${new Date().toISOString()} The Business starter (${process.pid}) found its seal's temp folder gone and made it again.`);
 } catch (error) { if (error.code !== 'EEXIST') return false; }
 const info = await lstat(folder).catch(() => null);
 return Boolean(info?.isDirectory() && info.uid === process.getuid() && !(info.mode & 0o077));
}
