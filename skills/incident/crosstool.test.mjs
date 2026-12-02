import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const business = readFileSync(new URL('../../roles/business-process.md', import.meta.url), 'utf8');
const incident = readFileSync(new URL('./SKILL.md', import.meta.url), 'utf8');
const linkSetup = business.match(/^6\. .+$/m)?.[0] ?? '';
const linkDone = business.split('## Done when')[1] ?? '';
const paging = incident.match(/^4\. .+$/m)?.[0] ?? '';
const notice = incident.match(/^7\. .+$/m)?.[0] ?? '';
const recovery = incident.match(/^8\. .+$/m)?.[0] ?? '';

test('A receiver in another company is outside link setup', () => {
  assert.match(linkSetup, /connect agreed links between the company's tools/i);
});

test('A setup command with a credential does not belong in the shared record', () => {
  assert.match(linkSetup, /record prerequisites and redacted commands or settings/i);
});

test('Link proof uses the real source with the established test safeguards', () => {
  assert.match(linkSetup, /`prove-it` to trigger a test at its actual source/i);
});

test('A pending notice stays private and its recovery edit needs its own approval', () => {
  assert.match(notice, /publish only after the owner approves that text/i);
  assert.match(notice, /pending drafts are absent from the signed-out public view before and after recovery/i);
  assert.match(recovery, /update notices under step 7/i);
});

test('An alert still in transit shares the manual incident identity or is reconciled first', () => {
  assert.match(paging, /the sender's dedup key/i);
  assert.match(paging, /open a missing incident with that key, or reconcile pending delivery first/i);
  assert.match(paging, /reuse the key on retries/i);
});

test('A reported outage without a sender key still looks up its incident', () => {
  assert.match(paging, /match the outage to its incident by the sender's dedup key when available/i);
});

test('A page from another outage cannot count as the current responder receipt', () => {
  assert.match(paging, /under company policy/i);
  assert.match(paging, /this incident's message addressed to the on-call responder/i);
  assert.match(paging, /in an approved inbox or get their acknowledgment/i);
});

test('A concurrent unrelated incident stays open', () => {
  assert.match(recovery, /close only matched incidents/i);
});

test('An initial alert without a supported recovery receipt leaves a delivery gap', () => {
  assert.match(linkDone, /each receiver shows its matched event and any supported recovery/i);
  assert.match(recovery, /trace.*recovery from .*source to each receiver.*delivery stop/i);
});

test('An alert lost before manual intake still has its delivery gap traced', () => {
  assert.match(recovery, /trace the alert and recovery from .*source to each receiver.*delivery stop/i);
});
