// Called under the ordinary pass lock. The resource stays pending in the tool
// until the bound job completes, so equal source times need no high-water mark.
import { createHash } from 'node:crypto';
import { join } from 'node:path';
import { specialistGrant } from './draft-installer-authority.mjs';
import { compatibleDraftWork, readNativeDraftWork } from './native-draft.mjs';
import { draftCursor, enqueue, privateJson } from './specialist-work.mjs';

export const draftBinding = (seat, grant) => createHash('sha256').update(JSON.stringify([
 seat.origin, seat.issuer, seat.installationId, seat.accountId, seat.principalId, seat.clientId, grant.grantId,
])).digest('hex');

export async function collectDraftWork(config, file, business, stop) {
 const settings = await privateJson(file);
 if (!compatibleDraftWork(settings.specialists?.happytohelp)) return false;
 const grant = await privateJson(join(config.folder, 'passes', 'native-draft-grant.json'));
 const signal = AbortSignal.any([stop, AbortSignal.timeout(25_000)]);
 const running = async () => (await business('read_handover', [], signal)).stopped === false;
 const acquired = specialistGrant(settings, file, grant, running, signal);
 if (!acquired) return false;
 const response = await readNativeDraftWork({ ...acquired, grant, signal });
 if (!response) return false;
 if (response.pending) {
  const { source_utc, wake_key } = response.pending;
  await enqueue(config.folder, 'happytohelp', source_utc, draftCursor(wake_key), {
   draftWork: draftBinding(acquired.admission, grant), wakeKey: wake_key,
  });
 }
 return true;
}
