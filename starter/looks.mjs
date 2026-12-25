import { createHash } from 'node:crypto';
import { openDoor } from './tool-events.mjs';

// What a manager would start a session for only to look at it again, looked at here without one. The manager names a read of a tool
// under the time in next-session, `look {"name":"<call>","arguments":{…}}`, and a session starts when its answer changes. In a help
// desk the owner keeps, two things that no list of who wrote shows are looked at unnamed: the owner's rules for the agent, and the
// team's answer to a question it left on a ticket where the customer still waits.
const everyMs = 10 * 60_000, againMs = 2 * 60_000, seldomMs = 2 * 60 * 60_000, most = 5, tries = 6;
const desk = 'happytohelp.outside_desk.list', ticket = 'happytohelp.outside_desk.read', answered = 'outside:happytohelp';
const fingerprint = value => createHash('sha256').update(JSON.stringify(value) ?? '').digest('hex');
const failed = (reason, code) => Object.assign(Error('This look cannot be made.'), { reason, code });

// `key` names a look in events.looks, so a line that stays the same keeps what it saw. A scope is most often the call's own name.
export function looksOf(lines, apps) {
 const find = tool => apps.find(({ app, listing }) => app === tool || listing === tool);
 const named = [...new Set(lines.filter(line => /^look\b/.test(line)))].map((key, index) => {
  let row;
  try { row = JSON.parse(key.slice(4)); } catch {}
  const name = typeof row?.name === 'string' ? row.name : '', { app, address } = find(name.split('.')[0]) ?? {};
  return { key, app, address, name, args: row?.arguments ?? {}, scope: row?.scope ?? name, of: row?.of,
   wrong: index >= most ? `only ${most} are made` : !row ? 'not JSON' : !app && 'no call of a tool of this company' };
 });
 const { app, address } = find('happytohelp') ?? {};
 return app ? [{ key: desk, app, address, name: desk, args: {}, scope: desk, own: true }, ...named] : named;
}

const reads = new Set();
async function ask({ app, name, args, scope, wrong }, business, cache, signal) {
 if (wrong) throw failed(wrong);
 const { rpc, call, installation_id } = await openDoor({ app, scope }, business, cache, signal);
 // A line can name any call, and it is made again and again: only one that the tool itself says changes nothing.
 if (!reads.has(name)) {
  const { tools } = await rpc('tools/list', {});
  if (!tools.find(tool => tool.name === name)?.annotations?.readOnlyHint) throw failed('no read that the tool offers under this scope', 'not_offered');
  reads.add(name);
 }
 return { answer: await call(name, args), installation_id };
}

// events.looks[key]: `was` is the answer the last session left behind, `saw` another one, `found` that one twice in a row, so that nobody
// is in the middle of writing. One that differs at every read, or cannot be read for about an hour, is found too, with the `reason`:
// not reading a tool is not the same as nothing new there. Such a one is told once.
function noted(row, value) {
 if (row.told && !row.fails) return row;
 if (row.was === undefined || row.was === value) return { was: value };
 if (row.saw === value) return { was: row.was, saw: value, found: true };
 const turns = (row.turns ?? 0) + 1;
 return { was: row.was, saw: value, turns, ...turns >= tries && { found: true, reason: 'its answer differs at every read: name the one field that matters, "of":"<field>"' } };
}

// An outage that wakes the manager by itself (alerts.mjs) is not counted here a second time.
const isDown = ({ app, address }, alerts = []) => alerts.some(({ id, until }) => !until && (id === `door:${app}` || id.startsWith(new URL(address).origin + '/')));
// Every start of a session or of the starter looks too, so the misses must also span that hour: many close together are one short fault.
function missed(row, reason, now) {
 const fails = (row.fails ?? 0) + 1, failingSince = row.failingSince ?? now;
 return { ...row, fails, failingSince, ...fails >= tries && now - failingSince >= (tries - 1) * everyMs && { reason, after: now + seldomMs, found: !row.told } };
}

// The tickets in the kept desk whose question from the agent stood at the last look and has an answer now. They wait as a customer's message does,
// for the short session (people.mjs), until one took them or the ticket waits no more.
function teamAnswers(events, row, { waiting = [] }, installation) {
 const at = Date.now(), open = new Map(waiting.map(item => [item.id, item])), before = events[answered]?.waiting ?? [];
 const fresh = (row.asked ?? []).filter(id => open.get(id)?.question_stands === false && !before.some(item => item.ticket === id))
  .map(id => ({ id: `${id}:${at}`, ticket: id, at, from: at, kind: 'wrote', open: { tool: ticket, args: { id } } }));
 const kept = before.filter(item => open.has(item.ticket));
 return fresh.length || kept.length !== before.length ? { ...events, [answered]: { installation, waiting: [...kept, ...fresh] } } : events;
}

// Makes every look once. Answers the events with what was found, and when to look next: soon where one saw something new.
export async function makeLooks(looks, events, business, cache, signal) {
 const before = events.looks ?? {}, now = Date.now(), rows = {};
 const answers = await Promise.allSettled(looks.map(look => now < (before[look.key]?.after ?? 0) ? undefined
  : ask(look, business, cache, AbortSignal.any([signal, AbortSignal.timeout(20_000)]))));
 for (const [index, look] of looks.entries()) {
  const { key, own, of } = look, row = before[key] ?? {}, { value: got, reason: error } = answers[index];
  if (error?.ended) throw error;
  if (error) {
   // A tool that refuses the desk's list has none yet, or the owner and the manager hear of it elsewhere (alerts.mjs, own-key.mjs).
   rows[key] = own && error.code ? { ...row, after: now + seldomMs } : look.app && isDown(look, events.alerts) ? row : missed(row, error.reason ?? 'unknown', now);
  } else if (!got) rows[key] = row;
  // The tool answers, and cannot read the desk behind it.
  else if (own && got.answer.connected && got.answer.look_error) rows[key] = missed(row, String(got.answer.look_error).slice(0, 200), now);
  else if (own) {
   const { answer } = got;
   events = teamAnswers(events, row, answer, got.installation_id);
   rows[key] = { ...noted(row, fingerprint((answer.rules ?? []).filter(({ from }) => from === 'owner').map(({ id, rule }) => [id, rule]))),
    asked: (answer.waiting ?? []).filter(item => item.question_stands).map(({ id }) => id), ...!answer.connected && { after: now + seldomMs } };
  } else {
   const value = of === undefined ? got.answer : String(of).split('.').reduce((part, name) => part?.[name], got.answer);
   rows[key] = value === undefined ? { ...row, found: !row.told, reason: `its answer has no ${of}` } : noted(row, fingerprint(value));
  }
 }
 return { events: JSON.stringify(rows) === JSON.stringify(before) ? events : { ...events, looks: rows },
  next: now + (Object.values(rows).some(({ saw, found }) => saw && !found) ? againMs : everyMs) };
}

// What a session is told of them. One that starts anyway hears of what was seen once, too.
const news = (looks, starting) => Object.entries(looks ?? {}).filter(([, row]) => !row.told && (row.found || starting && row.saw));
export const lookKeys = (looks, starting) => news(looks, starting).map(([key]) => key);
export const lookReasons = (looks, starting) => news(looks, starting).map(([key, { reason }]) => key === desk
 ? reason ? `The company's help desk could not be read through HappyToHelp for about an hour (${reason}), so nobody knows who waits there: see to it, and tell the owner what only they can mend`
  : `The owner's rules for you in their help desk changed: read them (${desk}), and see whether a draft of yours that still waits there breaks one`
 : reason ? `A look you asked for in next-session tells nothing (${reason}): ${key}` : `A look you asked for in next-session shows something new: ${key}`);

// A manager's session changes what the looks see by its own work, so each named one starts afresh after it. The rules are the owner's alone:
// one that changed while a session ran is still news. What it was not told waits for the next, and so does all of it after a session
// for messages, which knows of no look (`told` undefined).
export function looksAfter(looks, told) {
 return Object.fromEntries(Object.entries(looks ?? {}).map(([key, row]) => {
  if (key === desk) return [key, !told?.includes(key) ? { ...row, asked: undefined, after: undefined } : row.reason ? { ...row, found: false, told: true } : { was: row.saw }];
  if (!told) return [key, row];
  if (told.includes(key)) return [key, row.reason ? { ...row, found: false, told: true } : {}];
  return [key, row.found || row.told ? row : {}];
 }));
}
