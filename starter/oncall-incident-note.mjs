const nativeId = /^[\w.:-]{1,100}$/;
const activeIncidentStates = ['declared', 'acknowledged', 'mitigating'];
const severities = ['critical', 'warning', 'info'];

async function findActiveAlert(id, service, read) {
 const seen = new Set();
 let cursor;
 do {
  const { data } = await read('oncall.alerts.list', { service, state: 'active', limit: 100, ...(cursor && { cursor }) });
  const alert = data.alerts.find(row => row.id === id);
  if (alert) return alert;
  cursor = data.nextCursor;
  if (cursor !== undefined) {
   if (typeof cursor !== 'string' || !cursor || seen.has(cursor)) throw Error('Invalid Oncall alert page');
   seen.add(cursor);
  }
 } while (cursor);
}

function activeIncident(incident, service) {
 return incident.service === service && activeIncidentStates.includes(incident.state) && !incident.mergedInto &&
  !incident.sourceRecovery && !incident.manualPage;
}

function eligible(incident, service, alert) {
 return activeIncident(incident, service) && Array.isArray(incident.alerts) && incident.alerts.includes(alert);
}

function matchingNote(entry, text, admission) {
 const attribution = entry?.metadata?.agent;
 return entry?.kind === 'note' && entry.text === text && entry.actor === admission.clientId &&
  attribution?.client === admission.clientId && attribution.agent?.id === `oncall-client:${admission.clientId}` &&
  attribution.sponsor === admission.principalId && attribution.for?.id === admission.principalId;
}

export function acceptedOncallTrigger(alert, service) {
 if (alert?.service !== service || alert.state !== 'active' || alert.suppressed !== false ||
     !Array.isArray(alert.observations)) return;
 const trigger = alert.observations.find(row => row.intent === 'trigger');
 if (typeof trigger?.eventId !== 'string' || !trigger.eventId || trigger.incomplete !== false ||
     trigger.service !== service || trigger.generation !== alert.generation || !severities.includes(trigger.severity)) return;
 return trigger;
}

export async function prepareOncallIncidentNote(observation, read, admission) {
 const service = admission.targetId;
 if (observation.kind !== 'alert_raised' || observation.subject !== observation.id ||
     typeof observation.id !== 'string' || !nativeId.test(observation.id) ||
     typeof service !== 'string' || !nativeId.test(service)) return;
 const alert = await findActiveAlert(observation.id, service, read);
 // Match the original accepted trigger the ordinary watch observed. A later
 // incident change or a timeline note does not produce an alert trigger.
 const trigger = acceptedOncallTrigger(alert, service);
 const acceptedAt = Date.parse(trigger?.acceptedAt);
 if (!Number.isFinite(acceptedAt) || new Date(acceptedAt).toISOString() !== observation.at) return;

 const { data } = await read('oncall.incidents.list', {});
 const candidates = data.filter(incident => eligible(incident, service, alert.id));
 if (candidates.length !== 1 || typeof candidates[0].id !== 'string' || !nativeId.test(candidates[0].id)) return;
 const id = candidates[0].id;
 const { data: incidents } = await read('oncall.incidents.read', { id });
 const incident = incidents[0];
 if (incidents.length !== 1 || incident.id !== id || !eligible(incident, service, alert.id) ||
     !Number.isSafeInteger(incident.revision) || incident.revision < 1 || incident.revision === Number.MAX_SAFE_INTEGER ||
     !Array.isArray(incident.timeline)) return;
 const text = `Manager observation: Oncall accepted a ${trigger.severity} trigger at ${observation.at}. ` +
  `The alert (${alert.id}) was active and linked to this incident when checked.`;
 if (incident.timeline.some(entry => matchingNote(entry, text, admission))) return;
 return { name: 'oncall.notes.add', args: { incident: id, revision: incident.revision, text } };
}

export function isOncallIncidentNoteResult(value, args, admission) {
 if (!value || value.id !== args.incident || !activeIncident(value, admission.targetId) ||
     value.revision !== args.revision + 1 || !Array.isArray(value.timeline)) return false;
 return matchingNote(value.timeline.at(-1), args.text, admission);
}
