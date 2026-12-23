// A helper that is stuck: sessions that fail one after another, with nobody told. After the third the starter files one fault
// for `harness` with the Business, where Run Edit Run reads it, and says so when a session works again. Each goes in as one more
// line of the session it is about, in the state it ended in: it adds no session, and the owner reads nothing that is not so.
const after = 3;
const stamp = ms => new Date(ms).toISOString().replace(/\.\d{3}Z$/, 'Z').replace(/[-:]/g, '');
const seatOf = kind => kind === 'beside' ? 'specialist' : 'manager';
const change = (events, kind, row) => {
 const { [seatOf(kind)]: _, ...others } = events.failing ?? {};
 return { ...events, failing: { ...others, ...row && { [seatOf(kind)]: row } } };
};

// events.failing keeps, for each seat, how many sessions in a row failed, since when, how the last ones ended, and whether the
// fault is filed (`told`). `worked` marks a filed one whose end is still to be said.
export function noteSession(events, { kind, startedAt, code }, worked) {
 const row = events.failing?.[seatOf(kind)];
 if (worked) return row ? change(events, kind, row.told ? { ...row, worked } : undefined) : events;
 return change(events, kind, { count: (row?.count ?? 0) + 1, since: row?.since ?? startedAt, codes: [...row?.codes ?? [], code].slice(-after), told: Boolean(row?.told) });
}
export const noteTold = (events, kind) => change(events, kind, { ...events.failing[seatOf(kind)], told: true });
export const forget = (events, kind) => change(events, kind);

// The session.report arguments for the session that just ended, or null when there is nothing to say.
export function stuckReport(failing, { kind, startedAt, session }, sessions, version) {
 const seat = seatOf(kind), row = failing?.[seat];
 if (!row || (row.worked ? !row.told : row.told || row.count < after)) return null;
 // The runner names its session by the second it began, the starter's or a later one. One that ended before its first report has no row.
 const name = session ?? `${seat}-${stamp(startedAt)}`;
 const mine = sessions.find(entry => session ? entry.session === session : /^[a-z]+-\d{8}T\d{6}Z$/.test(entry.session) && entry.session.startsWith(seat) && entry.session >= name);
 const state = mine && !['started', 'working'].includes(mine.state) ? mine.state : row.worked ? 'finished' : 'stopped';
 const words = row.worked ? 'Sessions run again on this computer.'
  : `${row.count} sessions in a row failed on this computer. Run Edit Run has been told, and the next one starts by itself.`;
 const fault = { tool: 'harness', ...version && { version },
  words: `The helper is stuck: ${row.count} ${kind === 'setup' ? 'setup' : seat} sessions in a row failed, the last ones with ${row.codes.map(code => code < 0 ? 'no exit code' : `exit code ${code}`).join(', ')}. None has worked since ${new Date(row.since).toISOString()}. The starter goes on starting them.` };
 return ['--session', mine?.session ?? name, '--state', state, '--words', words,
  ...row.worked ? [] : ['--fault', JSON.stringify(fault)], ...mine?.report ? ['--if-newest', mine.report] : []];
}
