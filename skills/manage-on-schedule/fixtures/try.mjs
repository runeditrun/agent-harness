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
const [pass, watch, backup, update, role] = await Promise.all([
  read('../SKILL.md'),
  read('../../watch/SKILL.md'),
  read('../../backup-and-restore/SKILL.md'),
  read('../../take-update/SKILL.md'),
  read('../../../roles/manager.md'),
]);
const step = number => pass.split('\n').find(line => line.startsWith(`${number}. `));
const examples = skill => skill.split('```bash\n')[1].split('\n```')[0];
const healthProbe = examples(watch).match(/^.*-w .*\n(?:^ +[^\n]*\n)*/m)[0];
const stoppedCopy = examples(backup).match(/^.*df -k.*\n(?:^ +[^\n]*\n)*/m)[0];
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
  const copy = () => bash(stoppedCopy, { STATE: state, COPY: work, WORK: work, T: 'backup' });
  await copy();
  const destination = join(work, 'restore', 'backup');
  assert.equal((await stat(destination)).mode & 0o777, 0o700);
  const saved = join(destination, 'state', 'data');
  assert.equal(await readFile(saved, 'utf8'), 'before\n');
  await writeFile(join(state, 'data'), 'after\n');
  await assert.rejects(copy(), { code: 1 });
  assert.equal(await readFile(saved, 'utf8'), 'before\n');
});

// The skill itself is an instruction set. Check its decisions at the handoffs where
// a scenario would otherwise get contradictory or missing instructions.
test('a Business with no cloud grant can still manage authorized local tools', () => {
  assert.match(step(1), /hold cloud changes that lack their approved/);
  assert.match(step(1), /operating\/record\.md/);
  assert.doesNotMatch(step(1), /record\/handover\.json/);
});

test('the release gate rejects a published tag that does not match the checked commit', async t => {
  const fetchAndCheck = examples(update).match(/^.*git .*fetch .*\n(?:^ +[^\n]*\n)*/m)[0];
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
  const fetch = commit => bash(fetchAndCheck, { COPY: copy, UPSTREAM: upstream, TAG: 'v2', RELEASE_COMMIT: commit });
  await assert.rejects(fetch(checked), { code: 1 });
  await fetch(published);
  assert.match(step(5), /Resolve the published tag to its commit/);
  assert.match(step(6), /verified commit/);
  assert.match(update, /merge the verified tag/);
});

test('an expected redirect does not block a healthy update or its watch', () => {
  assert.match(update, /the recorded health check fails/);
  assert.match(update, /read back the recorded health check/);
  assert.match(role, /recorded health check and customer page/);
});

test('a failed update after an incompatible migration invokes the safe rollback path', () => {
  assert.match(step(6), /on failure follow `take-update` step 7/);
  assert.match(update, /check the old code reads the new schema; if not, fix forward/);
});

test('customer failures and version drift still count when liveness passes', () => {
  assert.match(step(4), /Recheck failures, including a version or commit mismatch even when health passes, a minute later/);
  assert.match(step(4), /confirmed failures and lost must-keeps through `incident`/);
  assert.match(step(8), /no unresolved failures/);
  assert.match(step(8), /checked_at` \(actual check time\)/);
  assert.match(step(8), /only ask for setup still undone/);
});

test('an older Business still gets its tool rows when it cannot accept open', () => {
  assert.match(step(8), /open` .*when the schema .*supports it/);
  assert.match(step(8), /record reporting limits/);
});

test('the manager rule leaves a recovered company tool running', () => {
  assert.match(step(9), /Leave a recovered company tool running/);
  assert.match(role, /Stop temporary processes you start/);
  assert.doesNotMatch(role, /Stop what you start/);
});
