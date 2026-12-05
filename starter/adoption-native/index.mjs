import { execFile } from 'node:child_process';
import { mkdtemp, readFile, realpath, rm, writeFile } from 'node:fs/promises';
import { basename, dirname, join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { isDeepStrictEqual as equal } from 'node:util';
import { checkedDirectory } from '../draft-installer.mjs';
import { childEnv } from '../processes.mjs';
import { privateJson } from '../specialist-work.mjs';
import { adoptionContext, managerLock } from './context.mjs';
import { adoptedSeat, AdoptionHold } from './policy.mjs';

const entry = fileURLToPath(import.meta.url);

function runGrant(config, file, folder, grantId) {
 const env = { ...childEnv(config), RER_STARTER_SETTINGS: file, MANAGER_RUNNER_PID: process.env.MANAGER_RUNNER_PID };
 const args = [config.rer, 'business', 'run', '--grant', grantId, '--', config.node, entry, '--child', folder];
 return new Promise((resolve, reject) => {
  const proc = execFile(config.node, args, { cwd: config.folder, env, timeout: 120_000, maxBuffer: 128 * 1024 },
   (error, stdout, stderr) => {
    if (error || stdout.trim() || !/^Cloud credential cleanup: (revoked|expired)\. Lease /m.test(stderr)) reject(Error());
    else resolve();
   });
  proc.stdin.on('error', () => {});
  proc.stdin.end();
 });
}

async function readNative(context) {
 const { accountId, databaseId, grantId, ownerEmail, installationId } = context;
 if (process.env.RER_BUSINESS_GRANT !== grantId || process.env.CLOUDFLARE_ACCOUNT_ID !== accountId ||
     !process.env.CLOUDFLARE_API_TOKEN) throw Error();
 // The ordinary manager waits for the short-lived Cloudflare grant to propagate.
 await delay(12_000);
 const sql = await readFile(new URL('./seat.sql', import.meta.url), 'utf8');
 const url = 'https://api.cloudflare.com/client/v4/accounts/' + accountId + '/d1/database/' + databaseId + '/query';
 const response = await fetch(url, { method: 'POST', redirect: 'error', signal: AbortSignal.timeout(45_000),
  headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + process.env.CLOUDFLARE_API_TOKEN },
  body: JSON.stringify({ sql, params: [ownerEmail, installationId] }),
 });
 if (response.status !== 200) throw Error();
 const body = await response.json(), page = body.result?.[0];
 if (body.success !== true || body.result.length !== 1 || page?.success !== true || page.results?.length !== 1 ||
     page.meta?.changes !== 0 || page.meta.rows_written !== 0) throw Error();
 return page.results[0];
}

export async function readAdoptedSeat(config, file, signal) {
 try {
  signal?.throwIfAborted();
  const generation = await managerLock(config.folder, file);
  if (!equal(await privateJson(file), config)) throw Error();
  const context = await adoptionContext(config, signal);
  signal?.throwIfAborted();
  const folder = await mkdtemp(join(config.folder, 'passes', '.hth-adoption-'));
  try {
   const start = Date.now();
   await writeFile(join(folder, 'input.json'), JSON.stringify({ generation, native: context.native }), { mode: 0o600, flag: 'wx' });
   // Wait for the existing lease runner's cleanup receipt even if the caller times out.
   await runGrant(config, file, folder, context.native.grantId);
   signal?.throwIfAborted();
   const row = await privateJson(join(folder, 'result.json'));
   if (await managerLock(config.folder, file) !== generation || !equal(await privateJson(file), config) ||
       !await context.unchanged()) throw Error();
   return { ...adoptedSeat(row, context.native, start, Date.now()), release: context.release, confirmBusiness: context.confirmBusiness };
  } finally {
   await rm(folder, { recursive: true, force: true });
  }
 } catch (error) {
  if (error instanceof AdoptionHold) throw error;
  throw new AdoptionHold('current native authority unavailable');
 }
}

async function child(folder) {
 const company = process.cwd(), file = process.env.RER_STARTER_SETTINGS;
 if (!folder || dirname(folder) !== join(company, 'passes') || !/^\.hth-adoption-[A-Za-z0-9]+$/.test(basename(folder)) ||
     await realpath(folder) !== folder) throw Error();
 await checkedDirectory(folder);
 const { generation, native } = await privateJson(join(folder, 'input.json'));
 if (await managerLock(company, file) !== generation) throw Error();
 const row = await readNative(native);
 if (await managerLock(company, file) !== generation) throw Error();
 await writeFile(join(folder, 'result.json'), JSON.stringify(row), { mode: 0o600, flag: 'wx' });
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
 try {
  if (process.argv.length !== 4 || process.argv[2] !== '--child') throw Error();
  await child(process.argv[3]);
 } catch { process.exitCode = 3; }
}
