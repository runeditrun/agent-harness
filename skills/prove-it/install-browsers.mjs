// Run from the company root with its seed directories (or individual lockfiles).
import { execFileSync, spawn } from 'node:child_process';
import { mkdirSync, readFileSync, rmdirSync, statSync } from 'node:fs';
import { basename, join, resolve } from 'node:path';
import { setTimeout as wait } from 'node:timers/promises';
import { browserFolder, browserFix } from './browser-runtime.mjs';

const budget = 300_000;
const started = performance.now();
const deadline = started + budget;
const timeout = AbortSignal.timeout(budget);
const interrupted = new AbortController();
const signal = AbortSignal.any([timeout, interrupted.signal]);
for (const name of ['SIGINT', 'SIGTERM']) process.once(name, () => interrupted.abort());

const root = process.cwd(), cache = join(root, browserFolder), lock = `${cache}.lock`;
const env = { ...process.env, PLAYWRIGHT_BROWSERS_PATH: cache, PLAYWRIGHT_SKIP_BROWSER_GC: '1' };
const packageName = /^(?:@playwright\/test|playwright(?:-core)?)$/;
const version = /^\d+\.\d+\.\d+(?:-[\w.-]+)?(?:\+[\w.-]+)?$/;

function pins(file) {
  const text = readFileSync(file, 'utf8');
  if (basename(file) === 'pnpm-lock.yaml') {
    return [...text.matchAll(/^ {2}['"]?\/?(?:@playwright\/test|playwright(?:-core)?)[@/](\d+\.\d+\.\d+(?:-[\w.-]+)?(?:\+[\w.-]+)?)(?=['":(])/gm)]
      .map(match => match[1]);
  }
  if (basename(file) === 'package-lock.json') {
    const npm = JSON.parse(text);
    if (npm.packages) return Object.entries(npm.packages)
      .filter(([path]) => packageName.test(path.split('node_modules/').at(-1)))
      .map(([, pkg]) => pkg.version).filter(pin => version.test(pin));
    const pinned = [];
    function dependencies(tree) {
      for (const [name, pkg] of Object.entries(tree ?? {})) {
        if (packageName.test(name) && version.test(pkg.version)) pinned.push(pkg.version);
        dependencies(pkg.dependencies);
      }
    }
    dependencies(npm.dependencies);
    return pinned;
  }
  throw new Error('Use a seed checkout, pnpm-lock.yaml or package-lock.json.');
}

function lockfiles(path) {
  if (statSync(path).isFile()) return [path];
  return execFileSync('git', ['-C', path, 'ls-files', '-z', '--', 'pnpm-lock.yaml', 'package-lock.json',
    ':(glob)**/pnpm-lock.yaml', ':(glob)**/package-lock.json'],
  { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], timeout: Math.max(1, Math.ceil(deadline - performance.now())), killSignal: 'SIGKILL' })
    .split('\0').filter(Boolean).map(file => join(path, file));
}

async function takeLock() {
  for (;;) {
    signal.throwIfAborted();
    try { mkdirSync(lock); return; }
    catch (error) { if (error.code !== 'EEXIST') throw error; }
    await wait(250, null, { signal });
  }
}

function install(pin) {
  signal.throwIfAborted();
  return new Promise((done, fail) => {
    // npm's CLI, Playwright and its download/extraction children share this process group.
    const child = spawn('npx', ['--yes', `--package=playwright@${pin}`, '--', 'playwright', 'install',
      'chromium', 'chromium-headless-shell'], { env, detached: true, stdio: ['ignore', 'inherit', 'inherit'] });
    const stop = () => {
      if (child.pid) try { process.kill(-child.pid, 'SIGKILL'); }
      catch (error) { if (error.code !== 'ESRCH') throw error; }
    };
    signal.addEventListener('abort', stop, { once: true });
    child.once('error', fail);
    child.once('close', code => {
      signal.removeEventListener('abort', stop);
      if (signal.aborted) fail(signal.reason);
      else if (code === 0) done();
      else fail(new Error(`Playwright ${pin} browser setup failed (exit ${code}).`));
    });
  });
}

try {
  const seeds = process.argv.slice(2);
  if (!seeds.length) throw new Error('Give the shared browser setup the company’s seed checkout paths or lockfiles.');
  await takeLock();
  try {
    const versions = new Set(seeds.flatMap(seed => lockfiles(resolve(seed)).flatMap(pins)));
    for (const pin of versions) {
      console.log(`Shared browser setup: Playwright ${pin} → ${cache}`);
      await install(pin);
    }
    console.log(`Shared browser setup complete: ${versions.size} Playwright version(s) in ${((performance.now() - started) / 1000).toFixed(1)}s (limit ${budget / 1000}s).`);
  } finally { rmdirSync(lock); }
} catch (error) {
  const reason = timeout.aborted || error.code === 'ETIMEDOUT' ? `Shared browser setup timed out after ${budget / 1000}s.`
    : interrupted.signal.aborted ? 'Shared browser setup interrupted.' : error.message.split('\n')[0];
  console.error(`${reason} ${browserFix}`);
  process.exitCode = 1;
}
