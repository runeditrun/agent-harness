import { createHash } from 'node:crypto';

// What a manager session starts from, taken from the handover the starter just read, and which of the owner's answers a
// finished session already dealt with.
const list = value => Array.isArray(value) ? value : [];
const recentMs = 3 * 24 * 3600_000, mostLength = 24_000;
const filled = value => value != null && value !== false && !(Array.isArray(value) && !value.length);

// The owner's words and what is still open, so that a session need not read the whole handover to find them. The prompt goes in
// on stdin and nothing here is kept in a file. '' where the handover holds nothing open, or too much: the session reads it then.
// With `work`, also what a session needs to act on it: the grants to run under, each tool the owner wants with their rule on it, and
// which replies the owner removed.
export function openNow(handover, { work = false, now = Date.now() } = {}) {
 const answers = list(handover.decision_answers), recent = answers.filter(row => !(Date.parse(row.at) < now - recentMs));
 const mail = handover.company_mail;
 const open = {
  standing_direction: handover.standing_direction,
  // One another computer is working on is left to it (wakes.mjs).
  requests: list(handover.requests).filter(row => !(row.state === 'working' && row.taken_by_this_computer === false)),
  decision_questions: handover.decision_questions,
  decision_answers: recent,
  older_decision_answers: answers.length - recent.length || undefined,
  fault_answers: handover.fault_answers,
  open_asks: handover.open_asks,
  stranded_needs: handover.stranded_needs,
  switches: handover.switches,
  company_mail: mail?.whose === 'manager' ? mail : undefined,
 };
 const some = Object.entries(open).filter(([, value]) => filled(value));
 if (!some.length) return '';
 if (work) some.push(...Object.entries({
  grants: list(handover.grants).filter(row => row.state === 'approved').map(({ id, name, account_id }) => ({ id, name, account_id })),
  cloudflare: handover.cloudflare,
  removed_replies: handover.removed_replies,
  wanted: list(handover.wanted).map(({ listing, name, words, beside, owner_rule, owner_workflow }) => ({ listing, name, words, beside, owner_rule, owner_workflow })),
 }).filter(([, value]) => filled(value)));
 const text = JSON.stringify(Object.fromEntries(some));
 return text.length > mostLength ? '' : text;
}

// The Business sets its one owner_answer time for an answer, and also for a switch pressed, a connection made, a key saved and
// more, a moment after it saved what it stands for. These fields move by themselves or are judged below; a change in any other,
// one this pack does not know included, may be what a wake stands for.
const moving = new Set(['wake', 'independent_new_work_at', 'legacy_new_work_at', 'sessions', 'requests', 'open_asks', 'stranded_needs',
 'decision_answers', 'decision_questions', 'number_reports', 'number_report_types', 'catalogue_receipt', 'instruction']);
const ownerWake = handover => list(handover.wake).find(row => row?.reason === 'owner_answer')?.at;
const answerKey = row => `${row.id} ${row.at}`;
const askKey = (row, reference) => JSON.stringify([row.class, row.session, reference]);
const asks = handover => new Map(list(handover.open_asks).map(row => [askKey(row, row.reference), row.asked_at]));
const questions = handover => [...list(handover.decision_questions), ...list(handover.open_asks)
 .filter(row => row.put_away_at || row.said_done_at || row.seen_at)
 .map(row => [row.class, row.reference, row.put_away_at, row.said_done_at, row.seen_at])].map(row => JSON.stringify(row));

export function handoverSeen(handover) {
 const rest = Object.keys(handover).filter(key => !moving.has(key)).sort().map(key => [key, handover[key]]);
 return { answers: new Set(list(handover.decision_answers).map(answerKey)), questions: new Set(questions(handover)),
  asks: asks(handover), wake: ownerWake(handover), fresh: new Map(), rest: createHash('sha256').update(JSON.stringify(rest)).digest('hex') };
}

// Follow the open asks even between the first and last reads of a pass. A connection can remove an unpressed
// ask without leaving an answer. Only the corresponding decision can explain a disappearance.
export function observeAnswers(seen, handover) {
 const open = asks(handover), closed = new Set();
 for (const [key, asked] of seen.asks) if (!open.has(key) || open.get(key) !== asked) closed.add(key);
 seen.asks = open;
 const wake = ownerWake(handover), advanced = wake && wake !== seen.wake;
 seen.wake = wake;
 for (const row of list(handover.decision_answers)) {
  const key = answerKey(row);
  if (seen.answers.has(key) || seen.fresh.has(key)) continue;
  if (row.answer === 'withdrawn') { seen.ambiguous = true; continue; }
  // The Business stamps the wake separately, advancing it past its previous value. For unequal times require
  // the matching open decision to have closed on this read. Never credit a later poll to this same answer.
  const matched = closed.delete(askKey(row, row.request_id ?? String(row.id)));
  const at = Date.parse(row.at), delay = Date.parse(wake) - at;
  const explains = advanced && (row.at === wake || (matched && delay >= 0 && delay <= 5000));
  seen.fresh.set(key, { id: String(row.id), at, wake: explains ? wake : undefined });
 }
 if (closed.size || questions(handover).some(key => !seen.questions.has(key))) seen.ambiguous = true;
}

// Only the answers this session explicitly named, and only wakes already present by the time it wrote the line.
export function answeredMeanwhile(pending, seen, handover, { answered, writtenAt }) {
 const wakes = pending.filter(row => row.reason === 'owner_answer');
 if (!wakes.length || !answered.length) return [];
 observeAnswers(seen, handover);
 const now = handoverSeen(handover);
 if (seen.ambiguous || now.rest !== seen.rest) return [];
 const dealt = new Set();
 for (const [key, { id, at, wake }] of seen.fresh) {
  if (!now.answers.has(key) || !answered.includes(id) || !(at <= writtenAt)) return [];
  if (Date.parse(wake) <= writtenAt) dealt.add(wake);
 }
 return wakes.filter(row => dealt.has(row.at));
}
