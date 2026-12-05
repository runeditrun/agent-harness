export const uptimeIncidentNoteScope = 'uptime:operate';

const nativeId = /^[\w.:-]{1,200}$/;

export async function prepareUptimeIncidentNote(observation, read, admission) {
 const { kind, id, subject, at } = observation;
 const startedAt = Date.parse(at);
 if (kind !== 'check_down' || typeof id !== 'string' || !nativeId.test(id) ||
     typeof subject !== 'string' || !nativeId.test(subject) || subject !== admission.targetId ||
     !Number.isFinite(startedAt) || new Date(startedAt).toISOString() !== at) return;

 // The watch selects an unimported trigger from the monitor's own availability
 // report. Re-read its coordination state, which can also be manually resolved.
 const incident = await read('uptime.incidents.read', { id });
 if (incident?.id !== id || incident.monitorId !== subject || incident.startedAt !== startedAt ||
     incident.endedAt !== null || incident.machineState !== 'open' ||
     !['open', 'acknowledged'].includes(incident.status) || incident.stopReason !== null) return;

 // A stable note on the selected incident, with no provider text or customer
 // details. The receiver attributes the comment to the acting agent and sponsor.
 const text = `Uptime confirmed this monitor failure at ${at}. Review the failed scheduled checks and verify service impact.`;
 return { name: 'uptime.incidents.note', args: { id, text } };
}

export function isUptimeIncidentNoteResult(value, args) {
 return value?.incidentId === args.id && typeof value.id === 'string' && nativeId.test(value.id) && value.version === 1;
}
