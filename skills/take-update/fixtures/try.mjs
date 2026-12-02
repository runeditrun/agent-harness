import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';

const guide = readFileSync(new URL('../SKILL.md', import.meta.url), 'utf8');
const blocks = [...guide.matchAll(/^```bash\n([\s\S]*?)^```/gm)].map(match => match[1]);
const examples = blocks.join('\n').split('\n');
const command = text => {
  const line = examples.find(line => line.startsWith(text));
  assert.ok(line, `missing example: ${text}`);
  return line;
};
const git = (cwd, ...args) => execFileSync('git', args, { cwd, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }).trimEnd();

function company(t) {
  const copy = mkdtempSync(join(homedir(), 'take-update-fixture-'));
  const worktree = copy + '-update';
  t.after(() => {
    rmSync(worktree, { recursive: true, force: true });
    rmSync(copy, { recursive: true, force: true });
  });
  git(copy, 'init', '-q', '-b', 'company');
  git(copy, 'config', 'user.name', 'Update Fixture');
  git(copy, 'config', 'user.email', 'update@example.invalid');
  writeFileSync(join(copy, 'company.txt'), 'Company settings\n');
  git(copy, 'add', 'company.txt');
  git(copy, 'commit', '-qm', 'Company changes');
  writeFileSync(join(copy, 'data.txt'), 'Original records\n');
  const recorded = git(copy, 'rev-parse', 'HEAD');
  const run = (script, vars = {}) => spawnSync('bash', ['-ec', script], {
    cwd: copy,
    encoding: 'utf8',
    env: {
      ...process.env, COPY: copy, WT: worktree, COMPANY_BRANCH: 'company',
      RECORDED_COMMIT: recorded, UPDATE_BRANCH: 'update/rehearsal', TAG: '', ...vars,
    },
  });
  return { copy, worktree, recorded, run };
}

const passed = result => assert.equal(result.status, 0, result.stderr || result.stdout);
const activate = blocks.find(block => /switch --detach[^\n]* "\$TESTED_COMMIT"\n/.test(block));
assert.ok(activate, 'missing activation example');
const record = blocks.find(block => block.includes('update-ref'));
assert.ok(record, 'missing branch advancement example');

test('a dry rehearsal needs no release tag and leaves the company branch at its recorded commit', t => {
  const { worktree, recorded, run } = company(t);
  passed(run(command('git worktree add ')));
  passed(run(command('git -C "$WT" commit --allow-empty')));
  assert.notEqual(git(worktree, 'rev-parse', 'HEAD'), recorded);
  assert.equal(git(worktree, 'rev-parse', 'HEAD^'), recorded);
  assert.equal(git(worktree, 'diff', 'HEAD^', 'HEAD'), '');
  assert.equal(git(worktree, 'rev-parse', 'company'), recorded);
});

test('activation refuses a newer original and refuses tracked changes', t => {
  const { copy, run } = company(t);
  git(copy, 'commit', '--allow-empty', '-qm', 'Tested update');
  const tested = git(copy, 'rev-parse', 'HEAD');
  git(copy, 'commit', '--allow-empty', '-qm', 'Later company change');
  const newer = git(copy, 'rev-parse', 'HEAD');
  assert.notEqual(run(activate, { TESTED_COMMIT: tested }).status, 0);
  assert.equal(git(copy, 'rev-parse', 'HEAD'), newer);

  git(copy, 'switch', '--detach', 'HEAD^^');
  git(copy, 'branch', '-f', 'company', 'HEAD');
  git(copy, 'switch', 'company');
  writeFileSync(join(copy, 'company.txt'), 'Uncommitted company change\n');
  assert.notEqual(run(activate, { TESTED_COMMIT: tested }).status, 0);
  assert.equal(readFileSync(join(copy, 'company.txt'), 'utf8'), 'Uncommitted company change\n');
});

test('activate the exact commit, preserve data, and advance the branch only on success', t => {
  const { copy, recorded, run } = company(t);
  git(copy, 'switch', '-c', 'tested');
  writeFileSync(join(copy, 'release.txt'), 'New release\n');
  git(copy, 'add', 'release.txt');
  git(copy, 'commit', '-qm', 'Tested update');
  const tested = git(copy, 'rev-parse', 'HEAD');
  git(copy, 'switch', 'company');
  writeFileSync(join(copy, 'data.txt'), 'Original records\nLater records\n');

  passed(run(activate, { TESTED_COMMIT: tested }));
  assert.equal(git(copy, 'rev-parse', 'HEAD'), tested);
  assert.equal(git(copy, 'rev-parse', 'company'), recorded);
  assert.equal(readFileSync(join(copy, 'data.txt'), 'utf8'), 'Original records\nLater records\n');

  const rollback = blocks.find(block => /switch --detach[^\n]* "\$RECORDED_COMMIT"\n/.test(block));
  assert.ok(rollback, 'missing rollback example');
  passed(run(rollback));
  assert.equal(git(copy, 'rev-parse', 'HEAD'), recorded);
  assert.equal(git(copy, 'rev-parse', 'company'), recorded);
  assert.equal(readFileSync(join(copy, 'data.txt'), 'utf8'), 'Original records\nLater records\n');

  passed(run(activate, { TESTED_COMMIT: tested }));
  passed(run(record, { TESTED_COMMIT: tested }));
  assert.equal(git(copy, 'symbolic-ref', '--short', 'HEAD'), 'company');
  assert.equal(git(copy, 'rev-parse', 'company'), tested);
});

test('recording the release refuses a checkout that moved after verification', t => {
  const { copy, recorded, run } = company(t);
  git(copy, 'commit', '--allow-empty', '-qm', 'Tested update');
  const tested = git(copy, 'rev-parse', 'HEAD');
  git(copy, 'reset', '--hard', recorded);
  git(copy, 'switch', '--detach', tested);
  git(copy, 'commit', '--allow-empty', '-qm', 'Later checkout change');
  const later = git(copy, 'rev-parse', 'HEAD');

  assert.notEqual(run(record, { TESTED_COMMIT: tested }).status, 0);
  assert.equal(git(copy, 'rev-parse', 'HEAD'), later);
  assert.equal(git(copy, 'rev-parse', 'company'), recorded);
});

test('recording the release leaves the branch alone when another worktree uses it', t => {
  const { copy, worktree, recorded, run } = company(t);
  git(copy, 'switch', '-c', 'tested');
  writeFileSync(join(copy, 'release.txt'), 'New release\n');
  git(copy, 'add', 'release.txt');
  git(copy, 'commit', '-qm', 'Tested update');
  const tested = git(copy, 'rev-parse', 'HEAD');
  git(copy, 'switch', '--detach', tested);
  git(copy, 'worktree', 'add', worktree, 'company');

  assert.notEqual(run(record, { TESTED_COMMIT: tested }).status, 0);
  assert.equal(git(worktree, 'rev-parse', 'HEAD'), recorded);
  assert.equal(git(worktree, 'status', '--porcelain'), '');
});

test('switching versions refuses to overwrite an ignored data path', t => {
  const { copy, run } = company(t);
  writeFileSync(join(copy, '.gitignore'), 'data.txt\n');
  git(copy, 'add', '.gitignore');
  git(copy, 'commit', '-qm', 'Keep local data out of Git');
  const recorded = git(copy, 'rev-parse', 'HEAD');
  git(copy, 'switch', '-c', 'tested');
  git(copy, 'add', '-f', 'data.txt');
  git(copy, 'commit', '-qm', 'Release ships a file at the same path');
  const tested = git(copy, 'rev-parse', 'HEAD');
  git(copy, 'switch', 'company');
  writeFileSync(join(copy, 'data.txt'), 'Newer local records\n');

  assert.notEqual(run(activate, { RECORDED_COMMIT: recorded, TESTED_COMMIT: tested }).status, 0);
  assert.equal(readFileSync(join(copy, 'data.txt'), 'utf8'), 'Newer local records\n');
  assert.equal(git(copy, 'rev-parse', 'HEAD'), recorded);
});
