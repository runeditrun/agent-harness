import { lstat, readFile, readdir, stat } from 'node:fs/promises';
import { join } from 'node:path';

// The key an owner made for their agent in one of their own tools. pack/own-key keeps it in creds/own-keys/<tool>: the tool's address
// on the first line, the key on the second. Where one is there it stands in for the Business's app.access, and nothing stands in for it.
export const ownKeysFolder = config => join(config.folder, 'creds', 'own-keys');
const isTool = /^[a-z][a-z0-9-]{0,63}$/, isKey = /^[A-Za-z0-9._~+/=-]{20,400}$/;

async function ownKey(config, tool) {
 const path = join(ownKeysFolder(config), tool);
 try {
  const info = await lstat(path);
  if (!info.isFile() || info.uid !== process.getuid() || info.mode & 0o077) throw Error('not private');
  const [address, key, more] = (await readFile(path, 'utf8')).replace(/\n$/, '').split('\n'), url = new URL(address);
  if (more !== undefined || url.origin !== address || url.protocol !== 'https:' || !isKey.test(key)) throw Error('not a key');
  return { address, key };
 } catch (error) {
  if (error.code === 'ENOENT') return null;
  // One that is there and cannot be used is the owner's to mend. It is no reason to go by another road.
  throw Object.assign(Error('The saved key cannot be used.'), { code: 'own_key_unusable' });
 }
}

// The Business as the watches ask it, with the owner's own key where one is kept. It is read for each look, so a new one counts at once.
// `installation` names the tool's installation where the Business knows it: what was heard before stays known.
export const withOwnKeys = (config, business, installation) => async (tool, args, signal) => {
 const { seed } = tool === 'app.access' ? JSON.parse(args[1]) : {};
 const own = isTool.test(seed ?? '') && await ownKey(config, seed);
 return own ? { seed, installation_id: installation(seed) ?? new URL(own.address).host, resource: own.address + '/mcp', access_token: own.key, own: true }
  : business(tool, args, signal);
};

// Which keys are kept, and since when: a word that changes with any of them.
export async function ownKeysNow(config) {
 const folder = ownKeysFolder(config), names = (await readdir(folder).catch(() => [])).filter(name => isTool.test(name)).sort();
 const kept = await Promise.all(names.map(async name => `${name} ${(await stat(join(folder, name)).catch(() => null))?.mtimeMs}`));
 return kept.join(', ');
}

// Why a door turned the owner's key away, or wants one: `status` and `code` are its answer.
export function ownKeyCode(own, status, code) {
 if (code === 'business_may_only_ask') return 'own_key_needed';
 if (!own) return undefined;
 return status === 401 ? 'own_key_ended' : status === 403 ? 'own_key_narrow' : code === 'policy_unset' ? 'own_key_no_rules' : undefined;
}

// What only the owner can mend, in their words. Each is one step on their Today, with the tool's own button.
const steps = {
 own_key_needed: name => [`Make a key for your agent in ${name}`, `${name} lets your Business ask and not enter. Your agent cannot see who writes there until it has a key from you.`],
 own_key_ended: name => [`Make a new key for your agent in ${name}`, `${name} no longer takes the key you made for your agent. It ended or was stopped, so your agent does not see who writes there.`],
 own_key_narrow: name => [`Make a key that may look and work in ${name}`, `The key you made for your agent in ${name} does not let it see who waits for an answer.`],
 own_key_no_rules: name => [`Set your agent's rules in ${name}`, `Your agent has a key for ${name}, but no rules yet for what it may do there, so ${name} refuses it.`],
 own_key_unusable: name => [`Save your agent's key for ${name} again`, `The key you saved for ${name} cannot be read on this computer, so your agent does not see who writes there.`],
};
const where = {
 own_key_no_rules: () => 'Only you can set them: open Agents there.',
 own_key_unusable: tool => `Only you hold it. In Terminal, in the company folder, run pack/own-key ${tool} and paste the key there, never in a chat.`,
};
const makeOne = tool => `Only you can make one: open Agents there, then Your own agent, and pick Look and work. Then, in Terminal, in the company folder, run pack/own-key ${tool} and paste it there, never in a chat.`;

// events.ownKeys keeps, for each tool, what is wrong with its key, since when, and the session the owner was told in. One failed look can
// be a passing fault, so they are told at the next one that finds the same, and once. It ends when the tool can be read again.
const againMs = 45_000;
export function noteOwnKeys(events, results, now = Date.now()) {
 const kept = { ...events.ownKeys };
 for (const { app, readable, code } of results) {
  const row = kept[app];
  if (steps[code]) {
   if (row?.code !== code || row.over) kept[app] = { code, since: now, ...row?.told && { told: row.told, session: row.session } };
   else if (!row.again && now - row.since >= againMs) kept[app] = { ...row, again: true };
  } else if (row && readable) {
   if (row.told) kept[app] = { ...row, over: true };
   else delete kept[app];
  }
 }
 return JSON.stringify(kept) === JSON.stringify(events.ownKeys ?? {}) ? events : { ...events, ownKeys: kept };
}

// The reports still to be made: session.report's arguments, and what events.ownKeys holds for that tool once it is made.
export function ownKeyReports(events, apps, now = Date.now()) {
 return Object.entries(events.ownKeys ?? {}).flatMap(([app, row]) => {
  const { name = app, address } = apps.find(entry => entry.app === app) ?? {}, session = row.session ?? `own-key-${app}-${Math.round(now / 1000)}`;
  const withdraw = row.told ? ['--withdraw', JSON.stringify([{ action: steps[row.told](name)[0] }])] : [];
  if (now < (row.after ?? 0)) return [];
  if (row.over) return [{ app, row: undefined, args: ['--session', session, '--state', 'finished', '--words', `Your agent can work in ${name} with your key.`, ...withdraw] }];
  if (row.told === row.code || !row.again) return [];
  const [action, words] = steps[row.code](name);
  const need = { kind: 'provider_sign_in', page: address, action, words, because: (where[row.code] ?? makeOne)(app), stands_still: 'answers' };
  return [{ app, row: { ...row, told: row.code, session }, args: ['--session', session, '--state', 'waiting', '--words', words, ...withdraw, '--need', JSON.stringify(need)] }];
 });
}
