import { createHash } from 'node:crypto';
import { ownerAnsweredAt } from './wakes.mjs';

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
 const mail = handover.company_mail;
 const open = {
  standing_direction: handover.standing_direction,
  // One another computer is working on is left to it (wakes.mjs).
  requests: list(handover.requests).filter(row => !(row.state === 'working' && row.taken_by_this_computer === false)),
  decision_questions: handover.decision_questions,
  decision_answers: list(handover.decision_answers),
  held_call_answers: list(handover.held_call_answers),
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
 const opening = Object.fromEntries(some);
 const all = JSON.stringify(opening);
 if (all.length <= mostLength) return all;

 // Keep the two histories together. If they don't fit, keep every current or undated row and all the same work.
 for (const key of ['decision_answers', 'held_call_answers']) {
  const rows = opening[key];
  if (!rows) continue;
  const recent = rows.filter(row => !(Date.parse(row.at) < now - recentMs));
  if (recent.length === rows.length) continue;
  if (recent.length) opening[key] = recent;
  else delete opening[key];
  opening[`older_${key}`] = rows.length - recent.length;
 }
 let text = JSON.stringify(opening);
 // Even the new count mustn't displace a previously fitting opening. Both prompts warn about uncounted holds.
 if (text.length > mostLength && opening.older_held_call_answers) {
  delete opening.older_held_call_answers;
  text = JSON.stringify(opening);
 }
 return text.length > mostLength ? '' : text;
}

// The Business sets its one owner_answer time for an answer, and also for a switch pressed, a connection made, a key saved and
// more, a moment after it saved what it stands for. These fields move by themselves or are judged below; a change in any other,
// one this pack does not know included, may be what a wake stands for.
const moving = new Set(['wake', 'independent_new_work_at', 'legacy_new_work_at', 'independent_owner_answer_at', 'held_call_answers', 'sessions', 'requests', 'open_asks', 'stranded_needs',
 'decision_answers', 'decision_questions', 'number_reports', 'number_report_types', 'catalogue_receipt', 'instruction']);
const answerKey = row => `${row.id} ${row.at}`;
const heldKey = row => `held ${row.approval_id} ${row.at}`;
const askKey = (row, reference) => JSON.stringify([row.class, row.session, reference]);
const asks = handover => new Map(list(handover.open_asks).map(row => [askKey(row, row.reference), row.asked_at]));
// A call that a tool holds for the owner's yes is an ask under the tool's own approval id, the one door-call.py names. Answered at the
// tool, it only leaves the list: no decision_answers row says so. A Business with held_call_answers lists it there in the same read.
const heldId = key => {
 const [kind, , reference] = JSON.parse(key);
 return kind === 'company_review' ? /[0-9a-f]{8}(?:[ -][0-9a-f]{4}){3}[ -][0-9a-f]{12}$/.exec(reference)?.[0].replaceAll(' ', '-') : undefined;
};
const questions = handover => [...list(handover.decision_questions), ...list(handover.open_asks)
 .filter(row => row.put_away_at || row.said_done_at || row.seen_at)
 .map(row => [row.class, row.reference, row.put_away_at, row.said_done_at, row.seen_at])].map(row => JSON.stringify(row));

export function handoverSeen(handover) {
 const rest = Object.keys(handover).filter(key => !moving.has(key)).sort().map(key => [key, handover[key]]);
 const answers = new Set([...list(handover.decision_answers).map(answerKey), ...list(handover.held_call_answers).map(heldKey)]);
 return { answers, questions: new Set(questions(handover)),
  asks: asks(handover), wake: ownerAnsweredAt(handover), fresh: new Map(), late: [], rest: createHash('sha256').update(JSON.stringify(rest)).digest('hex') };
}

// Follow the open asks even between the first and last reads of a pass. A connection can remove an unpressed
// ask without leaving an answer. Only the corresponding decision can explain a disappearance, except of a held call (heldId)
// and of what could not wait, which has no yes: only the manager takes that back.
export function observeAnswers(seen, handover) {
 const open = asks(handover), closed = new Set();
 for (const [key, asked] of seen.asks) if (!open.has(key) || open.get(key) !== asked) closed.add(key);
 seen.asks = open;
 const wake = ownerAnsweredAt(handover), advanced = wake && wake !== seen.wake;
 seen.wake = wake;
 // The read that finds a held call answered can show the wake it sets only to the next read.
 for (const row of seen.late) if (advanced && Date.parse(wake) <= row.read + 5000) row.wakes.push(wake);
 seen.late = [];
 for (const row of list(handover.decision_answers)) {
  const key = answerKey(row);
  if (seen.answers.has(key) || seen.fresh.has(key)) continue;
  if (row.answer === 'withdrawn') { seen.ambiguous = true; continue; }
  // The Business stamps the wake separately, advancing it past its previous value. For unequal times require
  // the matching open decision to have closed on this read. Never credit a later poll to this same answer.
  const matched = closed.delete(askKey(row, row.request_id ?? String(row.id)));
  const at = Date.parse(row.at), delay = Date.parse(wake) - at;
  const explains = advanced && (row.at === wake || (matched && delay >= 0 && delay <= 5000));
  seen.fresh.set(key, { id: String(row.id), at, wakes: explains ? [wake] : [] });
 }
 // A call can open and end between reads. The Business lists its answer together with the wake, even when their
 // stamps differ. Only a call the tool carried out leaves the independent wake alone.
 for (const row of list(handover.held_call_answers)) {
  const key = heldKey(row);
  if (row.outcome === 'executed' || seen.answers.has(key) || seen.fresh.has(key)) continue;
  seen.fresh.set(key, { id: row.approval_id, at: Date.parse(row.at), wakes: advanced ? [wake] : [] });
 }
 for (const key of closed) {
  const id = heldId(key);
  // On an older Business only the disappearance tells us, and the wake can come one read later.
  if (!handover.held_call_answers && id && !open.has(key)) {
   const row = { id, read: Date.now(), wakes: advanced ? [wake] : [] };
   seen.fresh.set(key, row);
   seen.late.push(row);
  }
  if (id || JSON.parse(key)[0] === 'cannot_wait') closed.delete(key);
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
 for (const [key, { id, at, read, wakes: set }] of seen.fresh) {
  // A held call that went without a wake was taken back or ran out: nobody answered it.
  if (read && !set.length) continue;
  if (!answered.includes(id) || (!read && (!now.answers.has(key) || !(at <= writtenAt)))) return [];
  for (const wake of set) if (Date.parse(wake) <= writtenAt) dealt.add(wake);
 }
 return wakes.filter(row => dealt.has(row.at));
}
