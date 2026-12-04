import { spawn } from 'node:child_process';
import { chmod, copyFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { nextWork } from '../wakes.mjs';

const local = path => fileURLToPath(new URL(path, import.meta.url));

// Start the joined entry point with a finished setup, the real rer CLI and a local model fixture.
export async function specialistStarter(root, business, handover, now) {
 const agent = join(root, 'claude'), settings = join(root, 'starter.json');
 await copyFile(local('specialist-agent.mjs'), agent);
 await chmod(agent, 0o700);
 await writeFile(join(root, 'clock'), String(now), { mode: 0o600 });
 await writeFile(join(root, 'starter-wakes.json'), JSON.stringify(nextWork(handover, {}, null, now).next), { mode: 0o600 });
 await writeFile(settings, JSON.stringify({ folder: root, harness: local('../..'), node: process.execPath,
  rer: local('../../node_modules/@runeditrun/rer/global/rer.mjs'), agent: { kind: 'claude', bin: agent }, ...business }), { mode: 0o600 });
 return () => spawn(process.execPath, ['--import', local('starter-clock.mjs'), local('../main.mjs'), settings],
  { cwd: root, env: business.env, stdio: 'ignore' });
}
