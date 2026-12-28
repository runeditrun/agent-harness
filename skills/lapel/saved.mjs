// The manager works from one private source note. The only write through a
// tool is lapel.submit. Neither the source nor any permission is changed.
import { spawnSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { readFile, rename, unlink, writeFile } from 'node:fs/promises';
import { compare, pickUp, pointer, prepare } from './pickup.mjs';
import { fingerprint, readCurrent } from './sources.mjs';

const read = async path => JSON.parse(await readFile(path, 'utf8'));
const scopes = {
  'stump.desk.read':'stump:desk', 'stump.drafts.preview':'stump:drafts',
  'lapel.status':'reviews:read', 'lapel.submit':'reviews:write'
};
// Keep the company-relative pack path. The pack can be a symlink and the
// door uses the original path to find this company's own connection.
const door = 'pack/skills/manage-on-schedule/door-call.py';
const launch = args => spawnSync('python3', ['-I', door, ...args], {
  encoding:'utf8', stdio:['ignore','pipe','inherit'], maxBuffer:16 * 1024 * 1024
});

// Keep private text and routing references off the command line.
async function temporary(path, value, run) {
  const scratch = path + '.' + randomUUID();
  await writeFile(scratch, JSON.stringify(value) + '\n', {mode:0o600, flag:'wx'});
  try { return await run(scratch); }
  finally { await unlink(scratch).catch(error => { if (error.code !== 'ENOENT') throw error; }); }
}

function tools(path) {
  return async (name, args) => {
    if (!Object.hasOwn(scopes,name)) throw Error('Unexpected review operation.');
    const state = name === 'lapel.status' && process.env.read_state;
    const params = {name, arguments:args, ...(state && {requestState:state})};
    const done = await temporary(path, params, file => launch([name.split('.')[0], 'rpc', 'tools/call',
      '--scopes', scopes[name], '--no-mail', '--params-file', file]));
    const result = done.stdout && JSON.parse(done.stdout);
    if (result?.requestState) throw Error(name + ' waits. Keep the original requestState for this call: ' + result.requestState);
    if (done.status !== 0 || result?.isError || !result?.structuredContent || result.resultType === 'input_required')
      throw Error(name + ' did not complete. ' + (result?._meta?.['com.runeditrun/error']?.code ?? 'Check the door.'));
    if (result._meta?.['com.runeditrun/notice']) throw Error(name + ' omitted later changes. Read afresh without read_state.');
    return result.structuredContent;
  };
}

// The door closes a key for good once a held write is declined, lapsed or refused.
export function submitKey(revision, { attempt = 1 }) {
  if (!Number.isSafeInteger(attempt) || attempt < 1) throw Error('attempt is a whole number: 2 for the second ask.');
  return 'lapel-submit-' + revision + (attempt > 1 ? '-' + attempt : '');
}

async function evidence(checks, call) {
  const {product_id, venue_id, claims, flags, rules} = checks;
  const list = await call('stump.desk.read', {action:'claims'});
  const review = await call('stump.desk.read', {action:'venue_rules', venue_id});
  if (review.venue_id !== venue_id || review.stale_rules.length || review.changes.length || review.pages.some(p => p.error))
    throw Error('Resolve the venue rules at source first.');
  const used = claims.map(id => list.items.find(c => c.id === id && (!c.product_id || c.product_id === product_id)));
  if (used.some(c => !c || c.stale || c.retired_at || c.kind === 'banned')) throw Error('Recheck the claims in Stump.');
  return {product_id, venue_id, flags, rules, used};
}

export async function visit([command, path, arg, option, ...extra]) {
  if (!path || extra.length || (command === 'ask' ? !arg : option))
    throw Error('Use inspect NOTE [CHOICE], ask NOTE CHECKED [CHOICE] or pickup NOTE [EARLIER_ID|--writer].');
  const record = () => read(path);
  const call = tools(path);
  if (command === 'pickup') {
    if (arg?.startsWith('-') && arg !== '--writer') throw Error('Use pickup NOTE [EARLIER_ID|--writer].');
    return pickUp(record, call, arg === '--writer' ? undefined : arg, arg === '--writer');
  }
  if (!['inspect','ask'].includes(command)) throw Error('Choose inspect, ask or pickup.');
  const choicePath = command === 'inspect' ? arg : option;
  const choice = choicePath ? await read(choicePath) : {sharing:'owner'};
  if (!choice?.sharing || Object.keys(choice).some(k => !['sharing','reviewerGrant','attempt'].includes(k)))
    throw Error('Choose sharing explicitly in the choice file.');
  const note = await record();
  const current = await readCurrent(() => note, call);
  const {snapshot, link} = current;
  const {text, stump} = snapshot;
  if (stump?.flagged) throw Error('Resolve the blocking flags in Stump first.');
  if (stump?.review === 'changes_requested') throw Error('Read the feedback in Compose and revise this post first.');
  if (stump?.review === 'stale') throw Error('Renew the Stump review on this revision first.');
  const input = prepare(current, choice);
  const checks = stump && await evidence(snapshot.checks, call);
  const key = submitKey(input.revision, choice);
  const checked = fingerprint([key, stump, checks]);
  if (command === 'inspect') {
    if (link) {
      const previous = await call('lapel.status', {id:link.id});
      const {tone} = compare(current, previous);
      const retarget = choicePath && ['pending','approved'].includes(tone) &&
        (previous.sharing !== input.sharing || previous.reviewerGrant !== input.reviewerGrant);
      if (!retarget && !['changed','recipients','expired'].includes(tone))
        throw Error('Existing review is ' + tone + '. Use pickup before asking again.');
    }
    return {state:'held', text, stump, checks, sharing:input.sharing, revision:input.revision, previousId:link?.id, checked};
  }
  if (checked !== arg || fingerprint(note) !== fingerprint(await record()))
    throw Error('The draft, checks or reader changed. Inspect and screen again.');
  const {id} = await call('lapel.submit', {...input, idempotency_key:key});
  const next = pointer(id, snapshot, input);
  await temporary(path, {...note, link:next}, async file => {
    if (fingerprint(note) !== fingerprint(await record())) throw Error('Source note moved. Match review ' + id + ' in History.');
    await rename(file, path);
  });
  return {state:'held', reviewId:id, revision:input.revision, next:'Use pickup for the current decision.'};
}
