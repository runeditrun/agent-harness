// The ordinary starter can observe new work before it has a queued wake.
// It holds the pass lock, requests only evidence, and queues source UTCs.
import { nativeSeat, pairedSpecialist } from './paired-specialist.mjs';
import { observeSpool } from './spool-triage.mjs';
import { enqueue, privateJson, spoolSourceBinding } from './specialist-work.mjs';

export async function collectSpoolWork(config, file, business, stop) {
 const admission = (await privateJson(file)).specialists?.spool;
 if (!nativeSeat('spool', admission) || !Number.isFinite(Date.parse(admission.observeAfter))) return;
 const signal = AbortSignal.any([stop, AbortSignal.timeout(25_000)]);
 const call = (name, args) => business(name, args, signal);
 if ((await call('read_handover')).stopped !== false) return;
 const binding = spoolSourceBinding(admission);
 if (!binding) return;
 const door = await pairedSpecialist('spool', admission, call, signal, true);
 const times = await observeSpool({ admission, callTool: door.read });
 for (const at of times) await enqueue(config.folder, 'spool', at, '', { source: binding });
}
