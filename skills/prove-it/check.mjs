// The owner's one browser command (skills/prove-it, "The owner allows the browser once"): runs the walks listed in
// tracks.json beside it, one after the other, each as `node walk.mjs <its arguments>` (a track whose first argument is `test-form.mjs` runs that script on the rest) from this folder (the Playwright
// folder), so the owner allows ONE command prefix (`node .rer/walk/check.mjs`) and every rerun after a fix is the
// same command. It prints each walk's own output (paths, statuses, counts; never a link) under a `# track N` line and
// exits 1 when any walk failed.
// tracks.json: an array of tracks, each an array of walk.mjs arguments, paths relative to this folder or absolute:
//   [["--base","http://127.0.0.1:8787","--pages","customer-pages.txt"],
//    ["--state","owner-state","--base","http://127.0.0.1:8787","--pages","owner-pages.txt","--out","out/owner"]]
// A track whose first argument is `run` is a command of the seed's own browser tests or a browser script of your own, run
// with no shell from the folder that holds this .rer (two above this file: the seed's checkout, or the company root when
// the seeds sit in ./<seed>), or from the folder `--in` names, relative to that one: ["run","node","tests/x.mjs"] in
// the first shape, ["run","--in","dispatch","node","tests/x.mjs"] in the second, so no wrapper changes folder. Inside the Codex
// sandbox no browser starts (it dies there): its first run is the escalated one (check-access, "Asking through your agent"). The local touched-test step and the hosted
// proof so share the one approval and the one browser.env.
// browser.env beside check.mjs (optional): NAME=VALUE lines (# comments) for what the browser needs on this computer,
// PLAYWRIGHT_BROWSERS_PATH, TMPDIR, HTTPS_PROXY ... Every walk runs with them; a value starting ./ or ../ is relative to
// this folder; a TMPDIR folder is made. They never go in front of the command and never as flags: the command is always
// exactly `node .rer/walk/check.mjs`. In a value, $SEED is the seed's folder and $PATH the caller's PATH (a seed's own bin
// folder: PATH=$SEED/.rer/node/node_modules/.bin:$PATH). Only the names are printed, never a value.
// Copy this file, walk.mjs, test-form.mjs and first-run.mjs here once, never a second folder: several tools are several tracks in the one
// tracks.json. The tracks hold what changes between runs, never this command.
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

if (process.env.CODEX_SANDBOX === 'seatbelt') { console.error(`no browser started: inside the Codex sandbox it dies at start-up; run this same command as its escalated command (check-access, "Asking through your agent")`); process.exit(3); }
const here = dirname(fileURLToPath(import.meta.url)), seed = resolve(here, '..', '..');
let tracks;
try { tracks = JSON.parse(readFileSync(join(here, 'tracks.json'), 'utf8')); }
catch (e) { console.error(`tracks.json beside check.mjs: ${e.name}`); process.exit(2); }
if (!Array.isArray(tracks) || !tracks.length || !tracks.every(t => Array.isArray(t) && t.every(x => typeof x === 'string'))) {
  console.error('tracks.json must be an array of tracks, each an array of walk.mjs argument strings'); process.exit(2); }
const env = { ...process.env };
if (existsSync(join(here, 'browser.env'))) {
  const names = [];
  for (const line of readFileSync(join(here, 'browser.env'), 'utf8').split('\n')) {
    const m = line.trim().match(/^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$/);
    if (!m) continue;
    let v = m[2].trim().replace(/^(["'])(.*)\1$/, '$2');
    if (/^\.\.?\//.test(v)) v = resolve(here, v);
    v = v.replaceAll('$SEED', seed).replaceAll('$PATH', process.env.PATH || '');
    env[m[1]] = v; names.push(m[1]);
  }
  if (env.TMPDIR) mkdirSync(env.TMPDIR, { recursive: true });
  if (names.length) console.log(`# browser.env: ${names.join(', ')}`);
}
let failed = 0;
tracks.forEach((args, i) => {
  console.log(`# track ${i + 1} of ${tracks.length}`);
  const form = args[0] === 'test-form.mjs', cmd = args[0] === 'run';
  const at = cmd && args[1] === '--in', dir = at ? resolve(seed, args[2]) : seed, run = args.slice(at ? 3 : 1);
  const r = cmd ? spawnSync(run[0] === 'node' ? process.execPath : run[0], run.slice(1), { cwd: dir, env, stdio: 'inherit' })
    : spawnSync(process.execPath, [join(here, form ? 'test-form.mjs' : 'walk.mjs'), ...args.slice(form ? 1 : 0)], { cwd: here, env, stdio: 'inherit' });
  if (r.error) console.error(`track ${i + 1}: ${r.error.code} starting ${run[0]} in ${dir}`);
  if (r.status !== 0) failed++;
});
console.log(`tracks ${tracks.length}, failed ${failed}`);
process.exitCode = failed ? 1 : 0;
