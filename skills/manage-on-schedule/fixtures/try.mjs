// Run with node --test. Exercise the documented commands on loopback and local files.
import { execFile } from 'node:child_process';
import { mkdir, mkdtemp, readFile, rm, stat, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { promisify } from 'node:util';

const exec = promisify(execFile);
const read = path => readFile(new URL(path, import.meta.url), 'utf8');
const [watch, backup, update] = await Promise.all([
  read('../../watch/SKILL.md'),
  read('../../backup-and-restore/SKILL.md'),
  read('../../take-update/SKILL.md'),
]);
const examples = skill => skill.split('```bash\n')[1].split('\n```')[0];
const healthProbe = examples(watch).match(/^.*-w .*\n(?:^ +[^\n]*\n)*/m)[0];
const stoppedCopy = backup.match(/^```bash\n(POINT=[\s\S]*?)^```/m)[1];
const bash = (script, env) => exec('bash', ['-c', script], { env: { ...process.env, ...env } });

async function scratch(t) {
  const path = await mkdtemp(join(tmpdir(), 'manager-pass-'));
  t.after(() => rm(path, { recursive: true, force: true }));
  return path;
}

test('the recorded probe verifies status and a configured redirect without following it', async t => {
  let receivedHeader;
  const server = createServer((request, response) => {
    receivedHeader = request.headers['x-fixture-session'];
    if (request.url === '/health') response.writeHead(200);
    else if (request.url === '/redirect') response.writeHead(302, { Location: '/ready' });
    else if (request.url === '/wrong') response.writeHead(302, { Location: '/signin' });
    else response.writeHead(503);
    response.end();
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => new Promise(resolve => server.close(resolve)));
  const base = `http://127.0.0.1:${server.address().port}`;
  const curlHome = await scratch(t);
  await writeFile(join(curlHome, '.curlrc'), 'header = "X-Fixture-Session: configured"\n');
  const probe = (path, expectedStatus = '', expectedRedirect = '') => bash(healthProbe, {
    CURL_HOME: curlHome,
    HEALTH_URL: base + path,
    EXPECTED_STATUS: expectedStatus,
    EXPECTED_REDIRECT: expectedRedirect,
  });

  await t.test('does not pick up a signed-in client configuration', async () => {
    await probe('/health');
    assert.equal(receivedHeader, undefined);
  });
  await t.test('accepts the configured redirect and an optional target', async () => {
    assert.equal((await probe('/redirect', '302', base + '/ready')).stdout, '');
    await probe('/redirect', '302');
  });
  await t.test('rejects a wrong target, failure status and connection failure', async () => {
    await assert.rejects(probe('/wrong', '302', base + '/ready'), { code: 1 });
    await assert.rejects(probe('/down'), { code: 1 });
    await assert.rejects(bash(healthProbe, { HEALTH_URL: 'http://127.0.0.1:0/health' }), { code: 7 });
  });
});

test('the stopped-state copy is private, verified and refuses a reused destination', async t => {
  const work = await scratch(t);
  const state = join(work, '.wrangler', 'state');
  await mkdir(state, { mode: 0o755, recursive: true });
  await writeFile(join(state, 'data'), 'before\n');
  const copy = () => bash(stoppedCopy, { DATA: state, WORK: work, T: 'backup' });
  await copy();
  const destination = join(work, 'restore', 'state-backup');
  assert.equal((await stat(destination)).mode & 0o777, 0o700);
  const saved = join(destination, 'data', 'data');
  assert.equal(await readFile(saved, 'utf8'), 'before\n');
  await writeFile(join(state, 'data'), 'after\n');
  await assert.rejects(copy(), { code: 1 });
  assert.equal(await readFile(saved, 'utf8'), 'before\n');
});

test('the release gate rejects a published tag that does not match the checked commit', async t => {
  const fetchAndCheck = examples(update);
  assert.doesNotMatch(fetchAndCheck, /\bgh\b/);

  const directory = await scratch(t);
  const upstream = join(directory, 'publisher');
  const copy = join(directory, 'company');
  const git = async (repository, ...args) => (await exec('git', ['-C', repository, ...args])).stdout.trim();
  await git(directory, 'init', '-q', upstream);
  await git(directory, 'init', '-q', copy);
  const identity = ['-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid'];
  await git(upstream, ...identity, 'commit', '--quiet', '--allow-empty', '-m', '[skip ci] checked');
  const checked = await git(upstream, 'rev-parse', 'HEAD');
  await git(upstream, ...identity, 'commit', '--quiet', '--allow-empty', '-m', '[skip ci] published');
  const published = await git(upstream, 'rev-parse', 'HEAD');
  await git(upstream, ...identity, 'tag', '-a', 'v2', '-m', 'Release v2');
  const fetch = commit => bash(fetchAndCheck, {
    COPY: copy, UPSTREAM: upstream, TAG: 'v2', RELEASE_COMMIT: commit,
    BASE: checked, COMPANY_BRANCH: published,
  });
  await assert.rejects(fetch(checked), { code: 1 });
  await fetch(published);
});
