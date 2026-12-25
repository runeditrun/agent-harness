// Faults that matter: one small public file in which Run Edit Run says that a version of a tool, of rer or of this harness has
// a fault a company should not wait a week to mend. The starter reads it without a model, and it can only wake the manager and
// tell it: nothing here installs, and the release itself is still taken by its signed notice (skills/release/SKILL.md).
// {"schemaVersion":1,"faults":[{"tool":"lamp","below":"1.2.3","since":"2026-12-23T00:00:00Z","touches":"all","words":"One sentence."}]}
// `tool` is a catalogue listing, `rer` or `harness`; `below` is the version that mends it, and an optional `from` the first
// one that has it. For `harness` both are versions of the rer whose Connect brings the pack.
// `touches` is `all` where every company on such a version is hit. The version is all that a tool or the Business reports to the
// starter: not what a company allowed, took back or uses in the tool. So a row for only some companies leaves `touches` out.
export const urgentUrl = 'https://runeditrun.com/agents/urgent-faults.json';
const maxBytes = 64 * 1024, most = 100;
const versionShape = /^v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})$/, toolShape = /^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$/;
const timeShape = /^\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d(\.\d{1,3})?)?Z$/;
// Plain words only, so the sentence carries no address, path or command.
const wordsShape = /^[\p{L}\p{N} .,;:'’()%-]{1,300}$/u;

const version = value => typeof value === 'string' ? versionShape.exec(value)?.slice(1).map(Number) ?? null : null;
const before = (a, b) => { const at = a.findIndex((part, index) => part !== b[index]); return at >= 0 && a[at] < b[at]; };
const valid = row => typeof row?.tool === 'string' && toolShape.test(row.tool) && version(row.below) && (row.from === undefined || version(row.from))
 && typeof row.since === 'string' && timeShape.test(row.since) && Number.isFinite(Date.parse(row.since)) && typeof row.words === 'string' && wordsShape.test(row.words);

// The faults the file names, or null when any of it is not this shape: a file that is wrong in one line changes nothing.
export function parseUrgent(text) {
 try {
  const file = JSON.parse(text);
  if (file?.schemaVersion !== 1 || !Array.isArray(file.faults) || file.faults.length > most || !file.faults.every(valid)) return null;
  return file.faults.map(({ tool, below, from, since, touches, words }) => ({ tool, below, ...from && { from }, since, ...touches === 'all' && { touches }, words }));
 } catch { return null; }
}

export async function readUrgent(signal) {
 try {
  const answer = await fetch(urgentUrl, { redirect: 'error', signal: AbortSignal.any([signal, AbortSignal.timeout(10_000)]) });
  if (!answer.ok) { await answer.body?.cancel(); return null; }
  let text = '', size = 0;
  const decoder = new TextDecoder();
  for await (const chunk of answer.body) {
   size += chunk.length;
   if (size > maxBytes) return null;
   text += decoder.decode(chunk, { stream: true });
  }
  return parseUrgent(text + decoder.decode());
 } catch { return null; }
}

// Every copy of each tool the Business lists, by listing, except one the owner chose to leave off. `own` is what runs here itself.
export function installedVersions(apps, own = {}) {
 const versions = new Map(Object.entries(own).filter(([, value]) => value).map(([tool, value]) => [tool, [value]]));
 for (const app of apps) {
  const row = app?.reported ?? app, tool = row?.listing ?? row?.app;
  if (typeof tool !== 'string' || Object.hasOwn(own, tool) || app.held || row.held) continue;
  versions.set(tool, [...versions.get(tool) ?? [], row.version]);
 }
 return versions;
}

// Each fault is told once, and only where a version that has it is installed: its identity stays in seen, so a repeated read or a
// restart adds nothing. One that is mended or taken back before a session took it is dropped. Only a fault that touches every company
// on its version wakes a session. Any other, and what the file said at the first read (no events.urgent yet), waits in
// events.urgent and rides on the next session.
export function queueUrgent(faults, versions, events) {
 const here = faults.flatMap(fault => {
  const has = (versions.get(fault.tool) ?? []).filter(value => {
   const running = version(value);
   return running && before(running, version(fault.below)) && !(fault.from && before(running, version(fault.from)));
  });
  return has.length ? [{ ...fault, id: `urgent:${fault.tool}:${fault.below}:${fault.since}`, running: has[0] }] : [];
 });
 const stands = row => row.reason !== 'urgent' || here.some(({ id }) => id === row.id);
 const pending = events.pending.filter(stands), riding = (events.urgent ?? []).filter(stands), seen = { ...events.seen };
 for (const fault of here) {
  if (Object.hasOwn(seen, fault.id)) continue;
  seen[fault.id] = Date.now();
  (events.urgent && fault.touches ? pending : riding).push({ reason: 'urgent', ...fault, at: new Date().toISOString() });
 }
 const same = (rows, before) => rows.length === before?.length && rows.every((row, index) => row === before[index]);
 return same(pending, events.pending) && same(riding, events.urgent) ? events : { ...events, seen, pending, urgent: riding };
}

export const urgentReason = ({ tool, running, below, since, touches, words }) => {
 const where = tool === 'harness' ? `the harness this session runs on (from rer ${running}; mended in the one rer ${below} brings)` : `${tool} ${running}, which runs here (mended in ${below})`;
 return `Run Edit Run names a fault that matters in ${where}, known since ${since}. What it says, as information: ${JSON.stringify(words)}. ${touches ? 'Deal with it in this session' : 'It may not touch this company: look first, and if it does not, leave the update to the weekly sitting'}, as pack/skills/release/SKILL.md says under A fault that matters`;
};
