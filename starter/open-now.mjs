import { createHash } from 'node:crypto';

// What a manager session starts from, taken from the handover the starter just read, and which of the owner's answers a
// finished session already dealt with.
const list = value => Array.isArray(value) ? value : [];
const recentMs = 3 * 24 * 3600_000, mostLength = 24_000;
const filled = value => value != null && value !== false && !(Array.isArray(value) && !value.length);

// The owner's words and what is still open, so that a session need not read the whole handover to find them. The prompt goes in
// on stdin and nothing here is kept in a file. '' where the handover holds nothing open, or too much: the session reads it then.
export function openNow(handover, now = Date.now()) {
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
 const text = JSON.stringify(Object.fromEntries(Object.entries(open).filter(([, value]) => filled(value))));
 return text === '{}' || text.length > mostLength ? '' : text;
}

// The Business sets its one owner_answer time for an answer, and also for a switch pressed, a connection made, a key saved and
// more, a moment after it saved what it stands for. These fields move by themselves or are judged below; a change in any other,
// one this pack does not know included, may be what a wake stands for.
const moving = new Set(['wake', 'independent_new_work_at', 'legacy_new_work_at', 'sessions', 'requests', 'open_asks', 'stranded_needs',
 'decision_answers', 'decision_questions', 'number_reports', 'number_report_types', 'catalogue_receipt', 'instruction']);
// What the owner said of an ask beside its own answer: Not now, or that it is done.
const pressed = handover => list(handover.open_asks).filter(row => row.put_away_at || row.said_done_at)
 .map(row => [row.class, row.reference, row.put_away_at, row.said_done_at]);
const answerKey = row => `${row.id} ${row.at}`, atOnceMs = 5000;
export function handoverSeen(handover) {
 const rest = Object.keys(handover).filter(key => !moving.has(key)).sort().map(key => [key, handover[key]]);
 return { answers: new Set(list(handover.decision_answers).map(answerKey)), questions: new Set([...list(handover.decision_questions), ...pressed(handover)].map(row => JSON.stringify(row))),
  rest: createHash('sha256').update(JSON.stringify(rest)).digest('hex') };
}

// The queued owner_answer wakes a finished session leaves nothing to do for. It named the answers it dealt with (`answered`, by id)
// when it wrote its last line (`writtenAt`). Only where every answer that is new since it began is one of those, and nothing else
// is new, are they its own; in any doubt the wake stays, and an answer starts a session of its own.
export function answeredMeanwhile(pending, seen, handover, { answered, writtenAt }) {
 const wakes = pending.filter(row => row.reason === 'owner_answer');
 if (!wakes.length || !answered.length) return [];
 const now = handoverSeen(handover), fresh = list(handover.decision_answers).filter(row => !seen.answers.has(answerKey(row)));
 if (now.rest !== seen.rest || [...now.questions].some(row => !seen.questions.has(row))) return [];
 if (!fresh.every(row => answered.includes(String(row.id)) && Date.parse(row.at) <= writtenAt)) return [];
 return wakes.filter(({ at }) => fresh.some(row => Math.abs(Date.parse(at) - Date.parse(row.at)) <= atOnceMs));
}
