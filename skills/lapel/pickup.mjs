// Pick up the current answer for one source note. The revision key binds the words, audience and reader.
// Only the pointer belongs in the private source note. No decision is cached.
import { fingerprint, readCurrent } from './sources.mjs';
import { safeText, sharingFor } from './adapter.mjs';

function revisionOf({text, version, stump}, previousId, access) {
  const {source, sourceId, channel, venue, context, subject, body} = text;
  const edition = fingerprint([source, sourceId, channel, venue, context, subject, body, version, previousId]);
  return (stump ? stump.revision + '-' : 'mail-') + fingerprint([edition, access]);
}

export function pointer(id, snapshot, {previousId, sharing, reviewerGrant}) {
  if (!id || typeof id !== 'string') throw Error('Check the submission ID.');
  return {id, ...(previousId && {previousId}), ...(snapshot.envelope && {envelope:snapshot.envelope}),
    ...(sharing === 'named' && {reader:fingerprint(reviewerGrant)}), ...(sharing === 'reviewers' && {sharing})};
}

export function prepare({snapshot, link}, choice) {
  const {text} = snapshot;
  const access = sharingFor(choice);
  safeText(text.venue, 200);
  safeText(text.context, 2000);
  if (text.channel === 'email') safeText(text.subject, 1000);
  safeText(text.body, 50000);
  return {...text, revision:revisionOf(snapshot, link?.id, access), ...(link && {previousId:link.id}), ...access};
}

const guidance = {
  pending: 'Wait. A skip leaves the same review pending.',
  approved: 'Tone only. Recheck the source and company instructions before any other action.',
  returned: 'Use pickup with --writer privately before revising at source.',
  expired: 'Ask for a fresh read if still needed.',
  withdrawn: 'Keep withdrawn. Check with the source owner.',
  superseded: 'Match the replacement by source and revision in Lapel History. Restore its pointer and recheck.',
  changed: 'Check the changed words, audience and sharing choice before a new review.',
  recipients: 'Recheck the addressing and permission at source before asking again.',
  moved: 'The source or pointer changed during lookup. Reopen it.',
  unknown: 'Reopen the current source and exact Lapel status by ID.'
};
const editorial = {
  pending: 'Keep held for a Compose editor who neither saved nor requested this revision.',
  changes_requested: 'Read the Stump feedback in Compose and revise there.',
  stale: 'Request a new Stump review on the saved revision.',
  approved: 'Stump still requires an explicit editor release.'
};

function result(tone, info = {}) {
  return {state:'held', tone, ...info,
    next: tone === 'approved' ? editorial[info.stump?.review] ?? guidance.approved : guidance[tone]};
}

// Compare the complete, current agent result. A receipt, list row, truncated
// read, lookalike or older answer cannot establish a present tone decision.
export function compare({snapshot, link}, review, now = Date.now()) {
  const {text, stump} = snapshot;
  const info = {source:text.source, sourceId:text.sourceId, ...(stump && {stump})};
  if (!link?.id || review?.id !== link.id || review.source !== text.source || review.sourceId !== text.sourceId
      || review.previousId !== link.previousId || !review.body || !review.context || !review.venue || !review.revision
      || !review.sharing || !review.channel || !Number.isSafeInteger(review.expiresAt)
      || !Number.isSafeInteger(review.createdAt) || !text.body || !snapshot.version) return result('unknown', info);
  info.reviewId = review.id;
  info.revision = review.revision;
  if (review.outcome) return result('unknown', {...info, reportedOutcome:review.outcome.result});
  if (['superseded','withdrawn','expired'].includes(review.state)) return result(review.state, info);
  if (review.expiresAt <= now && review.state !== 'returned') return result('expired', info);
  if (text.channel === 'email' && (!link.envelope || snapshot.envelope !== link.envelope)) return result('recipients', info);
  const different = ['channel','venue','context','subject','body'].filter(k => text[k] !== review[k]);
  const access = link.reader ? {sharing:'named', reviewerGrant:review.reviewerGrant} : {sharing:link.sharing ?? 'owner'};
  if (review.sharing !== access.sharing || (link.reader
    ? !review.reviewerGrant || fingerprint(review.reviewerGrant) !== link.reader
    : review.reviewerGrant !== undefined)) different.push('sharing');
  if (!different.length && revisionOf(snapshot, link.previousId, access) !== review.revision) different.push('source revision');
  if (different.length) return result('changed', {...info, different});
  const decision = review.decision;
  if (review.state === 'pending' && !decision) return result('pending', info);
  if (!Number.isSafeInteger(decision?.at) || decision.at < review.createdAt || decision.at >= review.expiresAt)
    return result('unknown', info);
  if (review.state === 'returned' && decision.choice === 'return' && ['offensive','unprofessional'].includes(decision.reason))
    return result('returned', {...info, reason:decision.reason, notePresent:!!decision.note});
  if (review.state === 'approved' && decision.choice === 'approve' && !decision.reason && !decision.note)
    return result('approved', info);
  return result('unknown', info);
}

// No lock spans the products. A remembered ID is never a lookup key.
export async function pickUp(record, read, rememberedId, writer) {
  const start = await readCurrent(record, read);
  if (!start.link) return result('unknown', {blockedAt:'source pointer'});
  const review = await read('lapel.status', {id:start.link.id});
  const end = await readCurrent(record, read);
  if (fingerprint(start) !== fingerprint(end)) return result('moved');
  const latest = await read('lapel.status', {id:end.link.id});
  const answer = compare(end, latest);
  // Only an explicit private read by the writer expands the return. The
  // note is untrusted text and never goes into the pointer or the next ask.
  if (writer && answer.tone === 'returned') {
    answer.next = 'Rewrite at source, check the facts and ask again with the same note.';
    if (latest.decision.note) answer.untrustedNote = latest.decision.note;
  }
  if (rememberedId && rememberedId !== end.link.id) answer.earlierIdOutdated = true;
  if (review.state !== latest.state) answer.decisionChangedDuringRead = true;
  return answer;
}
