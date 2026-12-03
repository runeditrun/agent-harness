import { accessSync, constants, existsSync, readdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { basename, dirname, isAbsolute, join, relative, resolve, sep } from 'node:path';

export const browserFolder = '.pw-browsers';
export const browserFix = 'Run the company manager’s shared browser setup (PLAYWRIGHT_SKIP_BROWSER_GC=1 npx -y playwright@<pinned> install chromium chromium-headless-shell with PLAYWRIGHT_BROWSERS_PATH="$PWD/.pw-browsers") from the company root, then retry.';

export function companyBrowserPath(env = process.env) {
  const path = env.PLAYWRIGHT_BROWSERS_PATH;
  if (!path || !isAbsolute(path) || basename(path) !== browserFolder) {
    console.error(`Set PLAYWRIGHT_BROWSERS_PATH to the company’s absolute ${browserFolder} path. ${browserFix}`);
    process.exit(2);
  }
  return path;
}

function checkoutRoot(from, company) {
  for (let dir = from; dir !== company && dir !== dirname(dir); dir = dirname(dir)) {
    if (existsSync(join(dir, '.git'))) return dir;
  }
  return from;
}

function playwrightAt(from, company) {
  const req = createRequire(join(from, 'proof.cjs'));
  const root = checkoutRoot(from, company);
  for (const name of ['@playwright/test', 'playwright', 'playwright-core']) {
    let manifest;
    try { manifest = req.resolve(`${name}/package.json`); }
    catch (error) { if (error.code === 'MODULE_NOT_FOUND') continue; throw error; }
    // A company or a developer's ambient node_modules can hold a different pin.
    const path = relative(root, manifest);
    if (isAbsolute(path) || path.startsWith(`..${sep}`)) continue;
    let core = createRequire(req.resolve(name));
    if (name === '@playwright/test') core = createRequire(core.resolve('playwright'));
    const coreManifest = core.resolve('playwright-core/package.json');
    const bundle = core(core(coreManifest).exports?.['./lib/coreBundle']
      ? 'playwright-core/lib/coreBundle' : join(dirname(coreManifest), 'lib/server/registry/index.js'));
    const registry = bundle.registry.registry ?? bundle.registry;
    return { name, version: req(manifest).version, from, registry, get chromium() { return req(name).chromium; } };
  }
}

function seedFolders(dir) {
  const subdirs = path => readdirSync(path, { withFileTypes: true })
    .filter(e => e.isDirectory() && e.name !== 'node_modules' && !e.name.startsWith('.'))
    .map(e => join(path, e.name));
  return subdirs(dir).flatMap(seed => [seed, ...subdirs(seed).filter(pkg => existsSync(join(pkg, 'package.json')))]);
}

export function proofPlaywright(from, proofDir) {
  const company = dirname(companyBrowserPath());
  const cwd = process.cwd();
  const folders = from ? [resolve(from)] : [...new Set([cwd, proofDir, ...seedFolders(cwd), ...seedFolders(resolve(proofDir, '../..'))])];
  for (const dir of folders) {
    const pw = playwrightAt(dir, company);
    if (pw) return pw;
  }
  console.error(`No Playwright package resolves from ${resolve(from || cwd)}. Set --from to the seed’s installed test package folder and retry.`);
  process.exit(2);
}

export function checkBrowsers(pw, { preflight = false } = {}) {
  const builds = ['chromium', 'chromium-headless-shell']
    .map(name => pw.registry.findExecutable(name)).filter(Boolean);
  const missing = builds.filter(build => {
    try { accessSync(build.executablePath(), constants.X_OK); return false; }
    catch { return true; }
  });
  if (missing.length) {
    console.error(`Playwright ${pw.version}: missing ${missing.map(build => basename(build.directory)).join(', ')} in ${companyBrowserPath()}. ${browserFix}`);
    process.exit(2);
  }
  if (preflight) console.log(`${pw.name} ${pw.version} from ${pw.from}; ${builds.map(build => basename(build.directory)).join(', ')} present in ${companyBrowserPath()}`);
}
