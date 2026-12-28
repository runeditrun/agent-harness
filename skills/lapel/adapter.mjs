import { createHash } from 'node:crypto';

const platformNames = {
  bluesky: 'Bluesky', mastodon: 'Mastodon', reddit: 'Reddit', linkedin: 'LinkedIn',
  x: 'X', threads: 'Threads', facebook: 'Facebook', instagram: 'Instagram',
  youtube: 'YouTube', tiktok: 'TikTok', pinterest: 'Pinterest',
};
// Lapel accepts this exact spelling. Never guess or normalize an owner's choice.
const grantId = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;
const digest = fields => createHash('sha256').update(JSON.stringify(fields)).digest('hex');

function text(value, max) {
  if (typeof value !== 'string' || !value.trim() || value.length > max) throw Error('Missing or oversized review text.');
  return value;
}

export function safeText(value, max) {
  text(value, max);
  if (/https?:|www\.|\b[A-Z0-9.-]+\.(?:com|net|org|io|app|test|invalid)\b|[@<>]|\{\{|\}\}|\b(?:\+?\d[\s().-]*){7,}\d\b|\r(?!\n)|[\u0000-\u0008\u000b\u000c\u000e-\u001f\u202a-\u202e\u2066-\u2069]/iu.test(value)) {
    throw Error('Review text contains a destination, markup, unresolved personalization or hidden control.');
  }
  return value;
}

function projectText(value, redactions, label, max) {
  let result = value;
  for (const { literal, token } of redactions) {
    text(literal, Infinity);
    if (!['name', 'address', 'link', 'identifier', 'customer detail'].includes(token)) throw Error('Unsupported redaction.');
    result = result.replaceAll(literal, '[' + token + ']');
  }
  try { return safeText(result, max); }
  catch (error) { throw Error(label + ': ' + error.message); }
}

// V1 handles text-only drafts. Convert basic paragraph, line-break and
// emphasis tags and block the rest, including link and image markup.
const mangoFooter = '<hr><p>{{physical_address}}</p><p><a href="{{unsubscribe_url}}">Unsubscribe</a></p>';
function plainMangoBody(html) {
  const entities = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ', '#39': "'" };
  const saved = text(html, Infinity);
  const authored = saved.endsWith(mangoFooter) ? saved.slice(0, -mangoFooter.length) : saved;
  return authored
    .replace(/<br\s*\/?>|<\/p>\s*<p>/gi, '\n')
    .replace(/<\/?(?:p|strong|b|em|i)>/gi, '')
    .replace(/&(#\w+|\w+);/g, (whole, name) => {
      if (!Object.hasOwn(entities, name)) throw Error('Unsupported entity in text-only newsletter.');
      return entities[name];
    });
}

export function readNative(source, result) {
  if (source === 'stump') {
    // `revision` counts the hand-off and `checked_revision` the draft item, so they differ after a hold or an earlier
    // edit. Stump gives a checked revision only while the item still has these words.
    if (result?.route !== 'handoff_draft' || result.state !== 'open' ||
        result.step?.may_post !== true || !Number.isSafeInteger(result.checked_revision) ||
        !Number.isSafeInteger(result.revision) || result.hold ||
        !result.step.requirement || !result.delivery) throw Error('Stump draft is not a current checked member hand-off.');
    const format = result.delivery.format;
    if (format !== 'post' && format !== 'reply') throw Error('Unknown Stump hand-off format.');
    // Native facts and rule evidence remain local. Include the actual route
    // and required disclosure in the binding without copying them into Lapel.
    return {
      id: text(result.id, 200), version: [result.revision, result.checked_revision, result.due_at],
      contextVersion: [result.person_id, result.step.account_handle, result.venue_id, result.thread_url, result.step.target,
        result.step.requirement.reason, result.disclosure_line],
      channel: format, venue: platformNames[result.venue?.platform] ?? 'Member community',
      body: text(result.draft_text, Infinity),
    };
  }
  if (source === 'mango') {
    const { campaign, revision } = result ?? {};
    if (campaign?.state !== 'draft' || revision?.state !== 'draft' ||
        campaign.activeRevisionId !== revision.id || !Number.isFinite(Date.parse(revision.updatedAt)) ||
        revision.subjectTest || result.subjectTest) throw Error('Mango needs a current saved draft with one subject.');
    if (typeof revision.emailBody !== 'string') throw Error('This Mango read leaves out the draft text.');
    const body = [revision.preheader, plainMangoBody(revision.emailBody)].filter(Boolean).join('\n\n');
    return {
      id: text(campaign.id, 200), version: [revision.id, revision.updatedAt],
      contextVersion: [revision.audienceId, revision.inclusionRuleJson, revision.exclusionRulesJson,
        revision.messageCategory, revision.emailBody],
      channel: 'email', venue: 'Mango newsletter', subject: text(revision.emailSubject, 1000), body,
    };
  }
  if (source === 'orbit') {
    const { draft } = result ?? {};
    if (!draft || draft.isStale !== false || draft.sentByHand ||
        !draft.recipientContactId || typeof draft.recipientEmail !== 'string' ||
        !Number.isSafeInteger(draft.revision) || draft.librarySelectionJson || draft.mergeReviewJson) {
      throw Error('Orbit needs a current, unsent plain-text draft.');
    }
    return {
      id: text(draft.id, 200), version: [draft.revision], channel: 'email', venue: 'Orbit outreach email',
      contextVersion: [draft.recipientContactId, draft.recipientEmail, draft.opportunityId],
      subject: text(draft.subject, 1000), body: text(draft.body, Infinity),
    };
  }
  throw Error('Unknown source.');
}

export function sharingFor({ sharing = 'owner', reviewerGrant }) {
  if (!['owner', 'reviewers', 'named'].includes(sharing)) throw Error('Check the sharing choice.');
  const named = sharing === 'named';
  if (named ? typeof reviewerGrant !== 'string' || !grantId.test(reviewerGrant) : reviewerGrant !== undefined) {
    throw Error('Named sharing needs the exact reviewerGrant from the owner. Omit it for other sharing.');
  }
  return named ? { sharing, reviewerGrant } : { sharing };
}

export function composeSubmission(source, nativeResult, request) {
  const { sourceId, context, mediaCheck, redactions = [], previousId, expiresAt } = request;
  if (!/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(sourceId) ||
      mediaCheck !== 'safe-text-reviewed') {
    throw Error('An opaque source ID and a producer privacy review are required.');
  }
  const { sharing, reviewerGrant } = sharingFor(request);
  const named = sharing === 'named';
  const native = readNative(source, nativeResult);
  // A mistyped literal would otherwise send the detail it was meant to hide.
  if (redactions.some(({ literal }) => !native.body.includes(literal) && !native.subject?.includes(literal))) {
    throw Error('A redaction matches nothing in the draft.');
  }
  const body = projectText(native.body, redactions, 'Body', 50000);
  const subject = native.channel === 'email' ? projectText(native.subject, redactions, 'Subject', 1000) : undefined;
  const reviewContext = safeText(context, 2000);
  const nativeDeadline = source === 'stump' ? Date.parse(native.version[2]) : Infinity;
  if (expiresAt !== undefined && (!Number.isSafeInteger(expiresAt) || expiresAt < 1)) throw Error('Invalid review deadline.');
  if (Number.isNaN(nativeDeadline)) throw Error('Stump hand-off has no valid deadline.');
  const deadline = Math.min(nativeDeadline, expiresAt ?? Infinity);
  // Extend only named revisions. Existing owner and all-reviewer bindings keep their original keys.
  const binding = digest([source, sourceId, native.id, native.version, native.contextVersion,
    native.subject ?? null, native.body, reviewContext, native.channel, native.venue, subject ?? null,
    body, sharing, Number.isFinite(deadline) ? deadline : null, previousId ?? null, ...(named ? [reviewerGrant] : [])]);
  return {
    local: { nativeId: native.id, nativeVersion: native.version, source, sourceId,
      redacted: body !== native.body || (subject !== undefined && subject !== native.subject) },
    input: { source, sourceId, revision: binding, ...(previousId ? { previousId } : {}),
      channel: native.channel, venue: native.venue, context: reviewContext,
      ...(subject === undefined ? {} : { subject }), body, sharing, ...(named ? { reviewerGrant } : {}),
      ...(Number.isFinite(deadline) ? { expiresAt: deadline } : {}) },
  };
}

const reviewed = ['source', 'sourceId', 'revision', 'previousId', 'channel', 'venue', 'context', 'subject', 'body',
  'sharing', 'reviewerGrant'];

// A read allowed before the decision or outcome came shows the new state without it. Only a new read has the rest.
const readAgain = { state: 'held', because: 'later-change-left-out', next: 'Run this again once without read_state.' };

// `because` keeps apart what the reviewer decided and what the source still has to show.
export function applyStatus({ reviewId, submitted, current, review, limited = false, sourcePaused = false, sourceMayProceed, now = Date.now() }) {
  const asked = submitted.input;
  const same = field => (review[field] ?? null) === (asked[field] ?? null);
  if (!reviewId || review?.id !== reviewId || !reviewed.every(same) || !Number.isSafeInteger(review.expiresAt) ||
      (asked.expiresAt !== undefined && !same('expiresAt'))) return { state: 'stale', because: 'different-review' };
  const changed = submitted.local.nativeId !== current.local.nativeId || current.input.revision !== asked.revision;
  const { choice, reason, note } = review.decision ?? {};

  // Feedback clears nothing, so it is passed on after the review expired or the source moved.
  if (review.state === 'returned' && choice === 'return') {
    return { state: changed ? 'stale' : 'rewrite', ...(changed && { because: 'draft-or-request-changed' }),
      ...(typeof reason === 'string' && { reason }), ...(typeof note === 'string' && { note }) };
  }
  // The reason and note of a return are missing here, and they matter even when the draft has changed.
  if (review.state === 'returned' && !review.decision) return readAgain;
  if (changed) return { state: 'stale', because: 'draft-or-request-changed' };
  if (review.expiresAt <= now) return { state: 'stale', because: 'expired' };
  if (review.state === 'pending') return { state: 'pending' };
  if (review.state !== 'approved' || (review.decision && choice !== 'approve')) return { state: 'stale', because: 'not-approved' };
  if (submitted.local.redacted) return { state: 'held', because: 'reviewer-saw-redacted-text' };
  if (limited || !review.decision) return readAgain;
  if (['used', 'unknown'].includes(review.outcome?.result)) return { state: 'held', because: 'may-already-be-used' };
  if (review.outcome) return { state: 'held', because: 'recorded-as-left-unused' };
  if (sourcePaused) return { state: 'held', because: 'source-paused' };
  return sourceMayProceed === true ? { state: 'tone-cleared' } : { state: 'held', because: 'tone-approved-source-unconfirmed' };
}
