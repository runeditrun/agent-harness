import { isDeepStrictEqual } from 'node:util';
import { enqueue, privateJson, saveWork } from './specialist-work.mjs';
import { nativeIncidentObservations } from './tool-events.mjs';
import { incidentNoteDoor, noteAdmission } from './incident-note-door.mjs';
import { prepareOncallIncidentNote, isOncallIncidentNoteResult } from './oncall-incident-note.mjs';
import { prepareUptimeIncidentNote, isUptimeIncidentNoteResult } from './uptime-incident-note.mjs';

const adapters = {
 uptime: { prepare: prepareUptimeIncidentNote, confirmed: isUptimeIncidentNoteResult },
 oncall: { prepare: prepareOncallIncidentNote, confirmed: isOncallIncidentNoteResult },
};
const replayMs = 30 * 24 * 60 * 60_000;

// These reads never advance a Business watch cursor or launch a writer.
// Only the original alert trigger / outage start can create this work item.
export async function pollIncidentNotes(company, seats, signal) {
 const timeout = AbortSignal.timeout(20_000);
 const active = signal ? AbortSignal.any([signal, timeout]) : timeout;
 await Promise.allSettled(Object.keys(adapters).map(async seed => {
  const admission = noteAdmission(seats?.[seed]);
  if (!admission) return;
  const door = await incidentNoteDoor(seed, admission, active);
  const rows = await nativeIncidentObservations(seed, admission, door.read);
  for (const row of rows) {
   active.throwIfAborted();
   await enqueue(company, seed, row.at, row.key, { incidentNote: true });
  }
 }));
}

export async function prepareIncidentNote({ company, handle, item, seat, running, signal }) {
 const { seed } = item, admission = noteAdmission(seat), adapter = adapters[seed];
 if (item.receipt) return JSON.stringify(item.receipt);
 if (!admission || !adapter || item.runner) return;
 const door = await incidentNoteDoor(seed, admission, signal);
 if (item.intent && item.bound !== door.binding) return;
 let confirmed = false;
 if (item.intent && seed === 'oncall') {
  // A note advances the incident revision. Reconcile its exact text, actor
  // and sponsor before making a fresh assessment of the original trigger.
  const args = item.intent.args;
  const { data } = await door.read('oncall.incidents.read', { id: args.incident });
  confirmed = data.length === 1 && adapter.confirmed(data[0], args, admission);
 }
 if (!confirmed) {
  const now = Date.now();
  const replayUntil = item.intent ? item.firstAttempt + replayMs : Infinity;
  if (item.intent && (!Number.isSafeInteger(item.firstAttempt) || item.firstAttempt > now || now >= replayUntil)) return;
  const rows = await nativeIncidentObservations(seed, admission, door.read);
  const matches = rows.filter(row => row.key === item.cursor && row.at === item.at);
  if (matches.length !== 1) return;
  const intent = await adapter.prepare(matches[0], door.read, admission);
  if (!intent || (item.intent && !isDeepStrictEqual(item.intent, intent))) return;
  // Repeat admission and the native grant check after the reads. The receiver
  // checks current authority, Pause and policy again inside the operation.
  const current = noteAdmission((await privateJson(process.env.RER_STARTER_SETTINGS)).specialists?.[seed]);
  if (!isDeepStrictEqual(current, admission)) return;
  const writer = await incidentNoteDoor(seed, current, signal);
  if (writer.binding !== door.binding || !await running() || Date.now() >= replayUntil) return;
  if (!item.intent) {
   item = { ...item, bound: writer.binding, firstAttempt: Date.now(), intent };
   await saveWork(company, handle, item);
  }
  if (!adapter.confirmed(await writer.write(intent, item.key), intent.args, admission)) return;
 }
 const { intent, ...work } = item;
 const receipt = { persisted_note_delta: 1 };
 await saveWork(company, handle, { ...work, receipt, reportPass: process.env.RER_SPECIALIST_PASS });
 return JSON.stringify(receipt);
}
