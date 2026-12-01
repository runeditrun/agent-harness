// The owner's one browser command (skills/prove-it, "A Codex owner's one browser command"): runs the walks listed in
// tracks.json beside it, one after the other, each as `node walk.mjs <its arguments>` (a track whose first argument is `test-form.mjs` runs that script on the rest) from this folder (the Playwright
// folder), so a Codex owner allows ONE command prefix (`node .rer/walk/check.mjs`) and every rerun after a fix is the
// same command. It prints each walk's own output (paths, statuses, counts; never a link) under a `# track N` line and
// exits 1 when any walk failed.
// tracks.json: an array of tracks, each an array of walk.mjs arguments, paths relative to this folder or absolute:
//   [["--base","http://127.0.0.1:8787","--pages","customer-pages.txt"],
//    ["--state","owner-state","--base","http://127.0.0.1:8787","--pages","owner-pages.txt","--out","out/owner"]]
// Copy this file, walk.mjs and test-form.mjs here; the tracks themselves hold what changes between runs, never this command.
import { spawnSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
let tracks;
try { tracks = JSON.parse(readFileSync(join(here, 'tracks.json'), 'utf8')); }
catch (e) { console.error(`tracks.json beside check.mjs: ${e.name}`); process.exit(2); }
if (!Array.isArray(tracks) || !tracks.length || !tracks.every(t => Array.isArray(t) && t.every(x => typeof x === 'string'))) {
  console.error('tracks.json must be an array of tracks, each an array of walk.mjs argument strings'); process.exit(2); }
let failed = 0;
tracks.forEach((args, i) => {
  console.log(`# track ${i + 1} of ${tracks.length}`);
  const form = args[0] === 'test-form.mjs';
  const r = spawnSync(process.execPath, [join(here, form ? 'test-form.mjs' : 'walk.mjs'), ...args.slice(form ? 1 : 0)], { cwd: here, stdio: 'inherit' });
  if (r.status !== 0) failed++;
});
console.log(`tracks ${tracks.length}, failed ${failed}`);
process.exitCode = failed ? 1 : 0;
