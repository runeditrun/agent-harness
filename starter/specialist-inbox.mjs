import { createHash } from 'node:crypto';
import { rm } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { read, save } from './private-json.mjs';
import { identifier, readActs } from './specialist-result.mjs';

const seats = new Map([
 ['uptime', 'status editor'], ['oncall', 'on-call responder'], ['lamp', 'status editor'],
 ['happytohelp', 'support agent'], ['errors-workbench', 'triage engineer'],
]);

function resultPath(folder, { installationId, eventId }) {
 const key = createHash('sha256').update(JSON.stringify([installationId, eventId])).digest('hex');
 return join(folder, 'passes', 'specialist-' + key + '.json');
}

function delivery(row, folder) {
 const { installationId, eventId, source, type, occurredAt, resourceId, leaseId, leaseUntil } = row;
 if (![installationId, eventId, source, type, resourceId, leaseId].every(identifier) ||
     !Number.isFinite(Date.parse(leaseUntil)) || !Number.isFinite(Date.parse(occurredAt))) throw Error('Invalid specialist event.');
 return {
  event: {
   seat: seats.get(source) ?? 'the specialist named by this tool’s agent-surface.json',
   installationId, eventId, source, type, resourceId, occurredAt: new Date(occurredAt).toISOString(),
  },
  ack: { installationId, eventId, leaseId }, until: Date.parse(leaseUntil),
  result: resultPath(folder, row),
 };
}

export class SpecialistInbox {
 constructor(folder, settingsFolder, business) {
  this.folder = folder;
  this.business = business;
  this.ackFile = resolve(settingsFolder, 'starter-specialist-ack.json');
  this.outgoing = undefined;
  this.retryAt = Infinity;
  this.lastWake = undefined;
  this.current = null;
 }

 // Stop or a failed pass leaves redelivery to the Business. A busy lock keeps its current lease.
 abandonLease() { this.current = null; }

 // Persist the exact request before sending. A lost HTTP response can be replayed, even after a restart.
 async acknowledge() {
  const result = resultPath(this.folder, this.outgoing);
  try {
   const receipt = await this.business('specialist.events.ack', ['--args-file', this.ackFile]);
   if (receipt.status !== 'acknowledged' || receipt.eventId !== this.outgoing.eventId) throw Error('Invalid specialist acknowledgement.');
   await rm(result, { force: true });
  } catch (error) {
   if (error.refusal === 'specialist_event_lease_unavailable') {
    // Keep the verified acts for the next lease, including after another computer leased the event.
    this.retryAt = 0;
   } else if (['specialist_event_acts_invalid', 'business_secret_shaped_values_are_not_accepted'].includes(error.refusal)) {
    await rm(result, { force: true });
    console.error('The Business refused the specialist result. Its acts must be checked on redelivery.');
   } else throw error;
  }
  await rm(this.ackFile);
  this.outgoing = null;
  this.current = null;
 }

 async next(wake) {
  if (this.outgoing === undefined) this.outgoing = await read(this.ackFile);
  if (this.outgoing) await this.acknowledge();
  if (this.current && this.current.until <= Date.now()) {
   this.current = null;
   this.retryAt = 0;
  }
  if (!this.current) {
   if (this.lastWake === wake && Date.now() < this.retryAt) return null;
   const { events, retryAt } = await this.business('specialist.events.pending', ['--args', '{"limit":1}']);
   if (!Array.isArray(events) || events.length > 1 || (events.length || retryAt !== null) && !Number.isFinite(Date.parse(retryAt))) {
    throw Error('Invalid specialist inbox.');
   }
   this.current = events.length ? delivery(events[0], this.folder) : null;
   this.retryAt = retryAt === null ? Infinity : Date.parse(retryAt);
   this.lastWake = wake;
  }
  if (!this.current || this.current.until <= Date.now()) return null;
  const { ack, result } = this.current;
  let acts;
  try { acts = await readActs(result); }
  catch (error) { if (error.code === 'ENOENT') return this.current; throw error; }
  const outgoing = { ...ack, acts };
  await save(this.ackFile, outgoing);
  this.outgoing = outgoing;
  await this.acknowledge();
  return null;
 }
}
