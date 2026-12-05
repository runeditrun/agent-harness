// The ordinary starter observes a project under the same seat that will own
// its queued work. A previously queued timestamp keeps its original authority.
import { nativeSeat, pairedSpecialist } from './paired-specialist.mjs';
import { resolveSpoolGrant } from './spool-installer.mjs';
import { observeSpool } from './spool-triage.mjs';
import { enqueue, privateJson, spoolSourceBinding } from './specialist-work.mjs';

export async function installerSpoolSeat(config, file, signal) {
 const setup = config.spoolInstallerSetup;
 const {grant, door} = await resolveSpoolGrant(config, file, signal);
 const admission = {operation:'spool.issues.update', issuer:setup.issuer, origin:setup.origin, installationId:setup.installationId,
  businessId:setup.businessId, executorId:setup.executorId, sponsorId:setup.principalId, project:setup.project,
  sourceCommit:setup.sourceCommit, observeAfter:setup.observeAfter, policyRevision:setup.policyRevision};
 const source = spoolSourceBinding(admission, grant.id);
 if (!source) throw Error('Incomplete Spool source');
 return {admission, door, source};
}

export async function collectSpoolWork(config, file, business, stop) {
 const settings = await privateJson(file);
 const signal = AbortSignal.any([stop, AbortSignal.timeout(25_000)]);
 const call = (name, args) => business(name, args, signal);
 let admission, source, door;
 const installer = Object.hasOwn(settings, 'spoolInstallerSetup');
 if (installer) {
  if (config.folder !== settings.folder) throw Error('Spool manager folder changed');
  ({admission, source, door} = await installerSpoolSeat(settings, file, signal));
 } else {
  admission = settings.specialists?.spool;
  if (!nativeSeat('spool', admission) || !Number.isFinite(Date.parse(admission.observeAfter))) return;
  if ((await call('read_handover')).stopped !== false) return;
  source = spoolSourceBinding(admission);
  if (!source) return;
  door = await pairedSpecialist('spool', admission, call, signal, true);
 }
 const times = await observeSpool({ admission, callTool: door.read });
 for (const at of times) await enqueue(config.folder, 'spool', at, '', { source, installer });
}
