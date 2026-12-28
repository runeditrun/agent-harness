// A draft the owner shares with one person stays bound to that person, through the commands an agent runs.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const bridge = fileURLToPath(new URL('../bridge.mjs', import.meta.url));
const grant = 'aaaaaaaa-1111-4111-8111-111111111111', other = 'bbbbbbbb-2222-4222-8222-222222222222';
const email = { draft: { id: 'draft-1', revision: 3, isStale: false, recipientContactId: 'contact-1',
  recipientEmail: 'reader@example.test', opportunityId: 'opportunity-1', subject: 'Your workshop', body: 'Please bring a notebook.' } };
const base = { sourceId: '33333333-3333-4333-8333-333333333333', context: 'A reminder for workshop attendees.',
  mediaCheck: 'safe-text-reviewed', previousId: 'review-0' };

const named = { ...base, sharing: 'named', reviewerGrant: grant };

function desk(t, source = 'orbit', native = email) {
  const dir = mkdtempSync(join(tmpdir(), 'lapel-bridge-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const file = (name, value) => { const path = join(dir, name); writeFileSync(path, JSON.stringify(value)); return path; };
  const run = (args, input) => spawnSync(process.execPath, [bridge, ...args],
    { input: JSON.stringify(input), encoding: 'utf8', timeout: 5000 });
  const binding = name => join(dir, name + '.binding');
  return {
    binding,
    project: (name, request) => run(['project', source, file(name + '.json', request), binding(name)], native),
    check(name, request, review, current = native, paused) {
      const facts = paused === undefined ? [] : [file('facts.jsonl', { paused })];
      const done = run(['check', binding(name), file('now.json', request), 'review-1', file('native.json', current),
        ...facts, '--source-may-proceed'], review);
      assert.equal(done.status, 0, done.stderr);
      return JSON.parse(done.stdout);
    },
  };
}
const approve = ({ idempotency_key, expiresAt = Date.now() + 3_600_000, ...submitted }) =>
  ({ ...submitted, id: 'review-1', state: 'approved', decision: { choice: 'approve' }, expiresAt });

test('an email clears only for the current review with the exact named choice', t => {
  const { project, check } = desk(t);
  const sent = project('named', named);
  assert.equal(sent.status, 0, sent.stderr);
  const submitted = JSON.parse(sent.stdout), review = approve(submitted);
  assert.deepEqual([submitted.sharing, submitted.reviewerGrant, submitted.previousId], ['named', grant, 'review-0']);
  assert.deepEqual(JSON.parse(project('named', named).stdout), submitted);
  const retargeted = JSON.parse(project('other', { ...named, reviewerGrant: other }).stdout);
  assert.notEqual(retargeted.idempotency_key, submitted.idempotency_key);
  assert.deepEqual(check('named', named, review), { state: 'tone-cleared' });
  assert.deepEqual(check('named', named, { ...review, state: 'superseded' }), { state: 'stale', because: 'not-approved' });

  // Lapel answers about another person, or about everyone.
  for (const answer of [{ reviewerGrant: other }, { reviewerGrant: undefined }, { sharing: 'reviewers', reviewerGrant: undefined }]) {
    assert.deepEqual(check('named', named, { ...review, ...answer }), { state: 'stale', because: 'different-review' });
  }
  // The owner has since chosen someone else, the owner alone or everyone.
  for (const request of [{ ...named, reviewerGrant: other }, base, { ...base, sharing: 'reviewers' }]) {
    assert.deepEqual(check('named', request, review), { state: 'stale', because: 'draft-or-request-changed' });
  }
});

test('a named choice that is missing, misspelled or mixed with other sharing submits nothing', t => {
  const { project, binding } = desk(t);
  for (const [at, choice] of [{ sharing: 'named' }, { sharing: 'named', reviewerGrant: '*' },
    { sharing: 'named', reviewerGrant: grant.toUpperCase() }, { sharing: 'named', reviewerGrant: [grant] },
    { sharing: 'owner', reviewerGrant: grant }, { sharing: 'reviewers', reviewerGrant: grant }, { reviewerGrant: grant }].entries()) {
    const name = 'refused-' + at, refused = project(name, { ...base, ...choice });
    assert.deepEqual([refused.status, refused.stdout, existsSync(binding(name))], [1, '', false], JSON.stringify(choice));
  }
});

test('a named post still depends on the selected Stump account and its pause read', t => {
  const post = { id: 'handoff', route: 'handoff_draft', state: 'open', revision: 3, checked_revision: 2,
    due_at: new Date(Date.now() + 3_600_000).toISOString(), person_id: 'member', venue_id: 'studio',
    delivery: { format: 'post', requested_account_id: 'teacher' }, draft_text: 'Please bring a notebook.',
    step: { may_post: true, account_handle: 'studio', target: 'Workshop forum', requirement: { reason: 'member' } } };
  const { project, check } = desk(t, 'stump', post);
  const review = approve(JSON.parse(project('post', named).stdout));
  assert.deepEqual(check('post', named, review, post, []), { state: 'tone-cleared' });
  const changed = { ...post, step: { ...post.step, account_handle: 'other' } };
  assert.deepEqual(check('post', named, review, changed, []), { state: 'stale', because: 'draft-or-request-changed' });
  assert.deepEqual(check('post', named, review, post, [{ scope: 'account', account_id: 'teacher' }]),
    { state: 'held', because: 'source-paused' });
});

test('owner and reviewers drafts still clear, and never for a named answer', t => {
  const { project, check } = desk(t);
  for (const request of [base, { ...base, sharing: 'reviewers' }]) {
    const name = request.sharing ?? 'owner', submitted = JSON.parse(project(name, request).stdout);
    assert.equal('reviewerGrant' in submitted, false);
    assert.deepEqual(check(name, request, approve(submitted)), { state: 'tone-cleared' });
    assert.equal(check(name, request, { ...approve(submitted), reviewerGrant: grant }).state, 'stale');
  }
});

test('a saved email keeps its envelope private and changing only Bcc invalidates the inspection', t => {
  const dir = mkdtempSync(join(tmpdir(), 'lapel-mail-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const run = (...args) => spawnSync(process.execPath, [bridge, ...args], { cwd: dir, encoding: 'utf8', timeout: 5000 });
  const note = { file: 'snd.0', venue: 'Craft club', context: 'A reminder for attendees.' };
  writeFileSync(join(dir, 'source.json'), JSON.stringify(note));
  const mail = bcc => writeFileSync(join(dir, note.file), 'From: host@sender.invalid\nTo: visitor@guest.invalid\n' +
    bcc + 'Message-ID: <event@sender.invalid>\nSubject: Workshop\n\nBring a notebook.\n');
  mail('');
  const before = run('inspect', 'source.json');
  assert.equal(before.status, 0, before.stderr);
  assert.doesNotMatch(before.stdout, /@/);
  const { checked, text } = JSON.parse(before.stdout);
  assert.equal(text.subject, 'Workshop');
  mail('Bcc: extra@guest.invalid\n');
  const after = JSON.parse(run('inspect', 'source.json').stdout);
  assert.deepEqual(after.text, text);
  assert.notEqual(after.checked, checked);
  const stale = run('ask', 'source.json', checked);
  assert.equal(stale.status, 1);
  assert.equal(stale.stdout, '');
});
