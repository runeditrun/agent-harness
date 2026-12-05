import { completedDecision, fields, wakeKey } from './native-draft-decision.mjs';

export const resource = 'happytohelp://draft-jobs/next';

export function workProjection(result, admission) {
 if (!fields(result, ['contents', '_meta', 'resultType', 'ttlMs', 'cacheScope']) ||
     result.resultType !== 'complete' || result.ttlMs !== 0 || result.cacheScope !== 'private' ||
     !completedDecision(result._meta, admission, false) || !Array.isArray(result.contents) || result.contents.length !== 1) return null;
 const [item] = result.contents;
 if (!fields(item, ['uri', 'mimeType', 'text']) || item.uri !== resource || item.mimeType !== 'application/json' || typeof item.text !== 'string') return null;
 const value = JSON.parse(item.text);
 if (!fields(value, ['pending'])) return null;
 const pending = value.pending;
 if (pending === null) return { pending: null };
 if (!fields(pending, ['source_utc', 'wake_key']) || !wakeKey(pending.wake_key) ||
     typeof pending.source_utc !== 'string' || pending.source_utc.length !== 24) return null;
 const time = Date.parse(pending.source_utc);
 if (!Number.isFinite(time) || new Date(time).toISOString() !== pending.source_utc) return null;
 return { pending: { source_utc: pending.source_utc, wake_key: pending.wake_key } };
}

function counts(value) {
 return fields(value, ['persisted_draft_delta', 'delivery_delta']) &&
  [0, 1].includes(value.persisted_draft_delta) && value.delivery_delta === 0;
}

export function executionReceipt(header) {
 if (!header) return null;
 const receipt = JSON.parse(header);
 if (!fields(receipt, ['client_id', 'decision_id', 'persisted_draft_delta', 'delivery_delta'])) return null;
 // JSON.parse keeps only the last value of a repeated member. This flat
 // receipt must have exactly four separators outside quoted strings.
 const separators = header.replace(/"(?:\\.|[^"\\])*"/g, '').match(/:/g);
 return separators?.length === 4 ? receipt : null;
}

export function countProjection(result, admission, installer) {
 if (!fields(result, ['content', 'structuredContent', 'resultType', 'isError', '_meta']) ||
     result.resultType !== 'complete' || result.isError !== false ||
     !Array.isArray(result.content) || result.content.length !== 1 || !counts(result.structuredContent)) return null;
 if (installer) {
  const execution = installer.execution;
  if (!execution ||
      execution.client_id !== installer.identity.clientId || !wakeKey(execution.decision_id) ||
      execution.persisted_draft_delta !== result.structuredContent.persisted_draft_delta ||
      execution.delivery_delta !== result.structuredContent.delivery_delta) return null;
 }
 if (!completedDecision(result._meta, admission, true, installer)) return null;
 const [item] = result.content;
 if (!fields(item, ['type', 'text']) || item.type !== 'text' || typeof item.text !== 'string') return null;
 const payload = JSON.parse(item.text);
 if (!counts(payload) || payload.persisted_draft_delta !== result.structuredContent.persisted_draft_delta) return null;
 return { persisted_draft_delta: payload.persisted_draft_delta, delivery_delta: 0 };
}
