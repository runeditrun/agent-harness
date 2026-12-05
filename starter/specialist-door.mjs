// Executed by the existing pass runner after it takes passes/.lock. Its stdout can
// enter a model prompt: emit only a fixed role name or an aggregate native receipt.
import { createHash } from 'node:crypto';
import { realpath } from 'node:fs/promises';
import { join } from 'node:path';
import { call } from './processes.mjs';
import { prepareIncidentNote } from './incident-note-work.mjs';
import { nativeSeat } from './paired-specialist.mjs';
import { installerSpoolSeat } from './spool-source.mjs';
import { prepareNativeWork } from './native-specialist-work.mjs';
import { observeCut } from './draft-cut.mjs';
import { specialistGrant } from './draft-installer-authority.mjs';
import { draftBinding } from './draft-work-source.mjs';
import { compatibleDraftWork, prepareNativeDraft } from './native-draft.mjs';
import { draftCursor, draftRoute, privateJson, readWork, saveWork, seeds } from './specialist-work.mjs';
import { pollToolEvents, toolSources } from './tool-events.mjs';

const replayMs = 30 * 24 * 60 * 60_000;
const proposalScopes = { lamp: 'lamp:draft', spool: 'spool:propose' };

async function offeredJob(seed, admission, business, signal) {
 const { origin, installationId, issuer, operation } = admission;
 if (!Object.hasOwn(proposalScopes, seed) || typeof operation !== 'string' ||
     !new RegExp('^' + seed + '\\.[a-z][a-z0-9_.]{1,80}$').test(operation) ||
     !installationId || !issuer || new URL(origin).protocol !== 'https:' || new URL(origin).origin !== origin) return false;
 const resource = origin + '/mcp';
 const discovery = await fetch(origin + '/.well-known/oauth-protected-resource/mcp', { signal, redirect: 'error' });
 if (!discovery.ok) return false;
 const metadata = await discovery.json();
 if (metadata.resource !== resource || !Array.isArray(metadata.authorization_servers) ||
     metadata.authorization_servers.length !== 1 || metadata.authorization_servers[0] !== issuer) return false;
 const access = await business('app.access', ['--args', JSON.stringify({ seed, scopes: [proposalScopes[seed]], installation_id: installationId })]);
 if (access.resource !== resource || access.installation_id !== installationId || access.seed !== seed || !access.access_token) return false;
 const result = await fetch(resource, {
  method: 'POST', redirect: 'error', signal,
  headers: { Authorization: 'Bearer ' + access.access_token, 'Content-Type': 'application/json', Accept: 'application/json, text/event-stream',
   Origin: origin, 'MCP-Protocol-Version': '2025-11-25' },
  body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/list', params: {} }),
 });
 if (!result.ok) return false;
 const rpc = await result.json();
 const tool = rpc.result?.tools?.find(tool => tool.name === operation);
 const inputs = Object.keys(tool?.inputSchema?.properties ?? {});
 const outputs = Object.entries(tool?.outputSchema?.properties ?? {});
 const classes = tool?._meta?.['com.runeditrun/classes'];
 // The installed caller-authored draft/proposal APIs require record data.
 // Only advertise an admitted job whose inputs and outputs keep it in-tool.
 return tool?._meta?.['com.runeditrun/scope'] === proposalScopes[seed] &&
  tool.annotations?.readOnlyHint === false && tool.annotations.openWorldHint === false &&
  Array.isArray(classes) && classes.length > 0 && classes.every(cls => ['standard', 'sensitive'].includes(cls)) &&
  tool.inputSchema.additionalProperties === false && inputs.length === 1 && inputs[0] === 'idempotency_key' &&
  tool.outputSchema.additionalProperties === false && outputs.length > 0 && outputs.every(([field, schema]) =>
   /_(count|delta)$/.test(field) && (schema.type === 'integer' || Number.isSafeInteger(schema.const)));
}

async function prepare(company, handle, config, item) {
 const admission = config.specialists?.[item.seed];
 const managedSpool = item.seed === 'spool' && Object.hasOwn(config, 'spoolInstallerSetup');
 if ((managedSpool || item.installer) && !(managedSpool && item.installer === true)) return;
 if ((!admission && !managedSpool) || !seeds.has(item.seed) || item.finished) return;
 const signal = AbortSignal.timeout(25_000);
 const business = (name, args) => call(config, name, args, signal);
 const running = async () => (await business('read_handover')).stopped === false;
 if (!await running()) return;
 // A native note and a Business watch may observe the same alert. A note
 // always requires its separate admission, including while reporting a receipt.
 if (item.incidentNote && !admission?.incidentNote) return;
 if (item.seed === 'happytohelp' && !draftRoute(item, admission)) return;
 if (item.receipt && !Object.hasOwn(item, 'draftWork')) return JSON.stringify(item.receipt);
 if (item.incidentNote) return prepareIncidentNote({ company, handle, item, seat: admission, running, signal });
 if (managedSpool) {
  if (item.runner || !item.source) return;
  const refreshInstaller = () => installerSpoolSeat(config, process.env.RER_STARTER_SETTINGS, signal);
  const installer = await refreshInstaller();
  return prepareNativeWork({company, handle, item, admission:installer.admission, business, running, signal, installer, refreshInstaller});
 }
 if (nativeSeat(item.seed, admission)) {
  if (item.runner) return; // A delegated job may already have used its key.
  return prepareNativeWork({ company, handle, item, admission, business, running, signal });
 }
 // A possibly committed native write cannot be reassigned to a proposal job.
 if (item.intent || item.source) return;
 if (item.seed === 'happytohelp') {
  const grant = await privateJson(join(company, 'passes', 'native-draft-grant.json'));
  // A different client, sponsor or grant can have its own replay namespace.
  const acquired = specialistGrant(config, process.env.RER_STARTER_SETTINGS, grant, running, signal);
  if (!acquired) return;
  const binding = draftBinding(acquired.admission, grant);
  const boundWork = Object.hasOwn(item, 'draftWork');
  if (boundWork && (!compatibleDraftWork(admission) || item.draftWork !== binding || draftCursor(item.key) !== item.cursor)) return;
  if (item.receipt) return JSON.stringify(item.receipt);
  const firstSend = !item.bound;
  const beforeCall = async () => {
   if (item.bound) return item.bound === binding && Date.now() < item.firstAttempt + replayMs;
   item = { ...item, bound: binding, firstAttempt: Date.now() };
   await saveWork(company, handle, item);
   if (boundWork && grant.installer && admission.version === '0.4.67') {
    const actor = [admission.accountId, admission.principalId, grant.installer.agentId];
    await observeCut('bind', handle, createHash('sha256').update(JSON.stringify(actor)).digest('hex'));
   }
   return true;
  };
  const onApproval = async approval => {
   if (item.draftApproval) return;
   // A repeated pending reply carries a fresh decision ID, even though its
   // approval ID is stable. Only the first send can witness the original ID.
   item = { ...item, draftApproval: firstSend ? approval : { id: approval.id } };
   await saveWork(company, handle, item);
  };
  const receipt = await prepareNativeDraft({ ...acquired, grant, key: item.key, boundWork, beforeCall, signal, firstSend,
   approval: item.draftApproval, onApproval });
  if (!receipt) return;
  item = { ...item, receipt, reportPass: process.env.RER_SPECIALIST_PASS };
  await saveWork(company, handle, item);
  return JSON.stringify(item.receipt);
 }
 let instructions;
 if (item.seed === 'uptime' || item.seed === 'oncall') {
  const source = (await toolSources(company)).find(source => source.seed === item.seed &&
   source.origin === admission.origin && source.installation_id === admission.installationId);
  if (!source) return;
  const [read] = await pollToolEvents([source], business, signal);
  if (read.status !== 'fulfilled') return;
  const matching = read.value.filter(row => item.cursor ? row.key === item.cursor : row.at === item.at);
  instructions = 'The authorized watch read completed. Active observations for this wake: ' + matching.length +
   '. Report the read and leave any separately approved drill with its manager.';
 } else {
  if (!await offeredJob(item.seed, admission, business, signal)) return;
  instructions = 'The serving paired door lists the admitted private job ' + admission.operation +
   '. Use only the admitted count-only path and this opaque idempotency key: ' + item.key +
   '. Follow the role. Keep the wake pending unless you verify the result in the tool.';
 }
 if (!await running()) return;
 await saveWork(company, handle, { ...item, runner: process.env.MANAGER_RUNNER_PID });
 return instructions;
}

async function main() {
 const [action, handle] = process.argv.slice(2);
 const company = process.cwd();
 const config = await privateJson(process.env.RER_STARTER_SETTINGS);
 if (await realpath(config.folder) !== await realpath(company) || !process.env.MANAGER_RUNNER_PID) return;
 const item = await readWork(company, handle);
 if (action === 'agent-done' && item.receipt) {
  await saveWork(company, handle, { ...item, agentDone: true });
  return 'recorded';
 }
 if (action === 'report') {
  if (item.receipt) {
   await saveWork(company, handle, { ...item, finished: true });
   if (!item.finished && item.seed === 'happytohelp' && item.draftWork && config.nativeDraftSetup?.version === '0.4.67') {
    await observeCut('after', handle);
   }
  }
  return item.finished || item.receipt ? 'done' : undefined;
 }
 if (action !== 'prepare') return;
 const brief = await prepare(company, handle, config, item);
 if (brief) {
  const saved = await readWork(company, handle);
  return [item.seed, saved.reportPass ?? process.env.RER_SPECIALIST_PASS, saved.agentDone ? 'account' : saved.receipt ? 'receipt' : 'provider', brief].join('\n');
 }
}

try {
 const result = await main();
 if (result) console.log(result);
 else process.exitCode = 78;
} catch { process.exitCode = 78; }
