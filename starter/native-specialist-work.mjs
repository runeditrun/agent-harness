// Only the locked pass prepares native work. An unconfirmed write keeps its
// exact call in the owner-only work file. The aggregate replaces it on readback.
import { createHash } from 'node:crypto';
import { isDeepStrictEqual } from 'node:util';
import { runLamp } from './lamp-incident.mjs';
import { runSpool } from './spool-triage.mjs';
import { pairedSpecialist } from './paired-specialist.mjs';
import { enqueue, privateJson, saveWork, spoolSourceBinding } from './specialist-work.mjs';
import { pollToolEvents, toolSources } from './tool-events.mjs';

const replayMs = 30 * 24 * 60 * 60_000;

async function observation(company, admission, item, business, signal) {
 const source = (await toolSources(company)).find(row => row.seed === 'uptime' &&
  row.origin === admission.uptimeOrigin && row.installation_id === admission.uptimeInstallationId);
 if (!source) return;
 const [sample] = await pollToolEvents([source], business, signal);
 if (sample.status !== 'fulfilled') return;
 const matches = sample.value.filter(row => row.at === item.at && (!item.cursor || row.key === item.cursor));
 if (matches.length === 1) return matches[0];
}

export async function prepareNativeWork({ company, handle, item, admission, business, running, signal, installer, refreshInstaller }) {
 if (installer ? item.installer !== true || item.source !== installer.source || Date.parse(item.at) < Date.parse(admission.observeAfter)
     : item.installer || (item.source && item.source !== spoolSourceBinding(admission))) return;
 const door = installer ? installer.door : await pairedSpecialist(item.seed, admission, business, signal);
 const uptime = () => observation(company, admission, item, business, signal);
 if (item.seed === 'lamp' && !item.cursor) {
  // A manager's independent timestamp and the ordinary watch can rediscover
  // the same outage. Only its canonical watch item may own the write.
  const row = await uptime();
  if (row) {
   await enqueue(company, 'lamp', row.at, row.key);
   await saveWork(company, handle, { ...item, finished: true });
  }
  return;
 }
 const binding = installer?.source ?? createHash('sha256').update(JSON.stringify([item.seed, admission.operation, admission.origin,
  admission.issuer, admission.installationId, admission.businessId, admission.sponsorId, admission.executorId,
  admission.project, admission.sourceCommit])).digest('hex');
 if (item.intent && (item.bound !== binding || Date.now() >= item.firstAttempt + replayMs)) return;
 const mutate = async (name, args) => {
  if (name !== admission.operation || Object.hasOwn(args, 'idempotency_key')) throw Error('Invalid write');
  const intent = { name, args };
  if (item.intent && !isDeepStrictEqual(item.intent, intent)) throw Error('Unresolved prior write');
  let writer = door;
  if (installer) {
   const current = await refreshInstaller();
   if (current.source !== installer.source || !isDeepStrictEqual(current.admission, admission) || !await running()) throw Error('Admission withdrawn');
   writer = current.door;
  } else {
   await door.checkRelease();
   const settings = await privateJson(process.env.RER_STARTER_SETTINGS);
   if ((item.seed === 'spool' && Object.hasOwn(settings, 'spoolInstallerSetup')) ||
       !isDeepStrictEqual(settings.specialists?.[item.seed], admission) || !await running()) throw Error('Admission withdrawn');
  }
  if (!item.intent) {
   item = { ...item, bound: binding, firstAttempt: Date.now(), intent };
   await saveWork(company, handle, item);
  }
  return writer.write(name, { ...args, idempotency_key: item.key });
 };
 const run = item.seed === 'lamp' ? runLamp : runSpool;
 const receipt = await run({ admission, item, callTool: door.read, mutate, uptime });
 if (!receipt) return;
 const { intent, runner, ...work } = item;
 await saveWork(company, handle, { ...work, receipt, reportPass: process.env.RER_SPECIALIST_PASS });
 return JSON.stringify(receipt);
}
