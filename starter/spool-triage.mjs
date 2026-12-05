// One native source timestamp must identify one issue in the admitted project
// before either an observed or manager-queued wake can acknowledge it.
const operation = 'spool.issues.update';
const read = 'spool.issues.read';
const hold = () => { throw Error('Spool work remains pending'); };
const validRevision = value => Number.isSafeInteger(value) && value >= 0 && value < Number.MAX_SAFE_INTEGER;
const validId = value => typeof value === 'string' && value.length > 0 && value.length <= 200;

function sourceAt(row, project) {
 if (row?.project !== project || !validId(row.id)) return;
 // A later ordinary repeat changes last_seen without creating triage work.
 let at;
 if (row.attention) {
  if (row.attention.issue === row.id && ['new_issue', 'regression'].includes(row.attention.kind)) at = row.attention.created;
 } else if (row.count > 0 || ['sentry-import-v1', 'rollbar-import-v1'].includes(row.algorithm)) {
  at = row.first_seen;
 }
 if (Number.isSafeInteger(at) && at > 0) return at;
}

async function* allIssues(callTool, project) {
 const { items } = await callTool('spool.issues.list', { project, state: 'all', limit: 100 });
 if (items.length < 100) {
  yield* items;
  return;
 }
 // A full native list cannot establish uniqueness. Continue using native
 // search; imported and restored alert dates can differ from last_seen.
 const seen = new Set();
 let cursor;
 do {
  const page = await callTool('spool.issues.search', { project, sort: 'latest', ...(cursor && { cursor }) });
  yield* page.rows;
  cursor = page.next;
  if (cursor !== null && (typeof cursor !== 'string' || !cursor || cursor.length > 1024 || seen.has(cursor))) hold();
  seen.add(cursor);
 } while (cursor);
}

// Only source timestamps cross the read-only observer boundary. A colliding
// timestamp yields one work item; its locked lookup refuses ambiguity.
export async function observeSpool({ admission, callTool }) {
 const since = Date.parse(admission.observeAfter), now = Date.now();
 if (!validId(admission.project) || !Number.isFinite(since)) hold();
 const times = new Set();
 // This list covers every open issue the serving issues.read can currently
 // read. Acknowledged work leaves the open list, revealing the next backlog.
 const { items } = await callTool('spool.issues.list', { project: admission.project, state: 'open', limit: 100 });
 for (const row of items) {
  const at = sourceAt(row, admission.project);
  if (row.state === 'open' && at >= since && at <= now) times.add(at);
 }
 return Array.from(times).sort((a, b) => a - b).map(at => new Date(at).toISOString());
}

async function findSource(callTool, project, at) {
 let match;
 for await (const row of allIssues(callTool, project)) {
  if (sourceAt(row, project) !== at) continue;
  if (match || row.state !== 'open') hold();
  match = row.id;
 }
 if (!match) hold();
 return match;
}

export async function runSpool({ admission, item, callTool, mutate }) {
 const project = admission.project, at = Date.parse(item.at);
 if (!validId(project) || !Number.isFinite(at) || at <= 0) hold();
 let args;
 if (item.intent) {
  args = item.intent.args;
  if (item.intent.name !== operation || args?.project !== project || args.state !== 'acknowledged' ||
      !validId(args.issue) || !validRevision(args.revision) || Object.keys(args).length !== 4) hold();
 } else {
  const issue = await findSource(callTool, project, at);
  args = { project, issue, state: 'acknowledged' };
 }
 const identity = { project, issue: args.issue };
 const current = await callTool(read, identity);
 if (current.id !== args.issue || sourceAt(current, project) !== at || !validRevision(current.revision)) hold();
 if (item.intent) {
  // A lost reply may leave the issue either side of this exact revision.
  const before = current.state === 'open' && current.revision === args.revision;
  const after = current.state === 'acknowledged' && current.revision === args.revision + 1;
  if (!before && !after) hold();
 } else {
  if (current.state !== 'open') hold();
  args.revision = current.revision;
 }
 const result = await mutate(operation, args);
 if (result?.state !== 'acknowledged' || result.revision !== args.revision + 1) hold();
 const saved = await callTool(read, identity);
 if (saved.project !== project || saved.id !== args.issue || saved.state !== 'acknowledged' ||
     saved.revision !== result.revision) hold();
 return { acknowledged_issue_delta: 1 };
}
