import { openDoor } from './tool-events.mjs';

// The one read any tool can offer about people outside the company: <tool>.outside.list, under events:read. Its contract is
// "People outside" in rer's modules/agent-door/ADOPTING.md. No tool is named here: whichever installed tool lists the read is asked.
const scope = 'events:read', offer = /^[a-z][a-z0-9-]*\.outside\.list$/;
const againMs = 60 * 60_000, emptyMs = 60_000, retryMs = 10 * 60_000, unpairedMs = 2 * 60 * 60_000, dayMs = 24 * 60 * 60_000;
// A customer in the help desk waits for an answer, so its list is read every minute; every other tool's every three.
const pollMs = people => people === 'customers' ? 60_000 : 3 * 60_000;
const id = /^[\w.:-]{1,200}$/, kind = /^[a-z][a-z_]{0,31}$/, call = /^[a-z][a-z0-9-]*(\.[a-z0-9_]+)+$/, name = /^[a-z][a-zA-Z0-9_]{0,40}$/;

// What a tool's door says to anybody (its scopes) comes first, so one that never offers events costs one public request an hour.
async function offered(source, business, cache, signal) {
 const response = await fetch(new URL('/.well-known/oauth-protected-resource/mcp', source.address), { redirect: 'error', signal });
 // A tool without this door, or with none at all, answers something else, and that is an answer.
 if (response.status >= 500) throw Object.assign(Error('The tool did not answer.'), { reason: `offer:http-${response.status}` });
 const { scopes_supported: scopes } = response.ok && await response.json().catch(() => null) || {};
 if (!Array.isArray(scopes) || !scopes.includes(scope)) return null;
 const { rpc, own } = await openDoor({ app: source.app, scope }, business, cache, signal);
 const { tools } = await rpc('tools/list', {});
 // The owner has no rules for their agent there yet, so the tool shows a key of theirs nothing. That says nothing of what it offers.
 if (own && !tools.length) throw Object.assign(Error('The tool showed nothing.'), { reason: 'offer:empty' });
 return tools.find(tool => offer.test(tool.name))?.name ?? null;
}

// offers: app -> { read, next, reason, wait }. Asked when the starter starts and every hour after, so a tool updated meanwhile is
// heard within the hour. What a tool offered stands while a later look fails. A tool that is not paired yet is asked less and less
// often (`wait`), and not at all while its own watch is already asking (`unpaired`): each refusal is a line in the owner's Activity.
// One that names no tool the company chose (`listing` null) cannot be paired yet, so it is not asked.
export async function findOffers(apps, offers, unpaired, business, cache, signal) {
 const seen = new Set();
 const due = (Array.isArray(apps) ? apps : []).filter(({ app, address, listing } = {}) => typeof app === 'string' && typeof address === 'string'
  && listing !== null && address.startsWith('https://') && !seen.has(app) && seen.add(app) && !unpaired.has(app) && Date.now() >= (offers.get(app)?.next ?? 0));
 await Promise.all(due.map(async source => {
  try {
   const read = await offered(source, business, cache, AbortSignal.any([signal, AbortSignal.timeout(10_000)]));
   offers.set(source.app, { read, next: Date.now() + againMs });
  } catch (error) {
   if (error.ended) throw error;
   const known = offers.get(source.app), owner = error.code === 'tool_not_chosen';
   const wait = owner ? unpairedMs : error.code === 'seed_token_unavailable' ? Math.min(unpairedMs, 2 * (known?.wait ?? retryMs / 2)) : undefined;
   offers.set(source.app, { read: known?.read ?? null, next: Date.now() + (wait ?? (error.reason === 'offer:empty' ? emptyMs : retryMs)), reason: error.reason ?? 'offer:network', wait, owner });
  }
 }));
 return due.length > 0;
}

// A session is what pairs a tool, so after one that ended well the tools that were not paired are asked at once; and those that
// waited for the owner to add them (`owner`), once the owner's choice changed.
export function askAgain(offers, owner) {
 for (const offer of offers.values()) if (offer.wait && offer.owner === owner) Object.assign(offer, { next: 0, wait: undefined });
}

function row(event, tool) {
 const { open } = event, at = Date.parse(event.at), args = Object.entries(open.args);
 if (!id.test(event.id) || !kind.test(event.kind) || !Number.isFinite(at) || typeof event.waits !== 'boolean' || !call.test(open.tool)
  || open.tool.split('.')[0] !== tool.split('.')[0] || args.length > 5 || !args.every(([key, value]) => name.test(key) && typeof value === 'string' && id.test(value))) {
  throw Object.assign(Error('An event is not ids and times.'), { reason: `${tool}:shape` });
 }
 return { id: event.id, ticket: event.id, at, kind: event.kind, open: { tool: open.tool, args: open.args }, ...!event.waits && { note: true } };
}

// Asks from a day before the oldest event still waiting, or the newest one known: a tool lists an event within a day of its time.
export const outsideReader = (tool, people) => async (ask, open, state) => {
 // Held mail never comes from this list, so its wait must not widen every look.
 const waiting = (state?.waiting ?? []).filter(({ held }) => !held).map(({ at }) => at), known = Object.values(state?.seen ?? {});
 const oldest = Math.min(Date.now(), known.length ? Math.max(...known) : state?.since ?? Date.now(), ...waiting) - dayMs;
 const found = new Map();
 for (let since = new Date(oldest).toISOString(); ;) {
  const { events, more } = await ask(tool, { since }), before = found.size;
  // Missing pagination evidence cannot clear a customer who may be on the next page.
  if (people === 'customers' && (!Array.isArray(events) || typeof more !== 'boolean')) throw Object.assign(Error('Incomplete page.'), { reason: `${tool}:shape` });
  for (const event of events) found.set(event.id, row(event, tool));
  if (!more) break;
  if (found.size === before) throw Object.assign(Error('Pages did not advance.'), { reason: `${tool}:pages` });
  since = events.at(-1).at;
 }
 // A tool that lists more reads more for it, so a busy one is asked less often: past a hundred events, up to five times less.
 // An event more than a minute ahead of this clock waits for its time.
 return { wrote: [...found.values()].filter(({ at }) => at <= Date.now() + 60_000), reach: -Infinity,
  every: pollMs(people) * Math.min(5, Math.max(1, found.size / 100)) };
};
export const outsideDoor = (read, people) => ({ scope, every: pollMs(people), read: outsideReader(read, people), people });
