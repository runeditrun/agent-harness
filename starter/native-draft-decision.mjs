import { isDeepStrictEqual } from 'node:util';

export const wakeKey = value => typeof value === 'string' && value.length === 36 &&
 /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(value);

export function fields(value, required, optional = []) {
 return value !== null && typeof value === 'object' && !Array.isArray(value) &&
  required.every(key => Object.hasOwn(value, key)) && Object.keys(value).every(key => required.includes(key) || optional.includes(key));
}

const identifier = value => typeof value === 'string' && !!value.trim() && value.length <= 200 && !/[\x00-\x1f]/.test(value);
const reviewKey = 'com.runeditrun/review';
const receiptKey = 'com.runeditrun/receipt';
const decisionKey = 'com.runeditrun/decision';
const approvalKey = 'com.runeditrun/approval';
const actions = ['autonomous', 'review', 'approval'];

function permittedCompanyPolicy(policy) {
 if (!identifier(policy?.rule) || !identifier(policy.revision)) return false;
 const required = ['decision', 'rule', 'revision'];
 if (policy.decision === 'allow') return fields(policy, required);
 if (policy.decision !== 'hold' || !fields(policy, [...required, 'approvers', 'wait']) ||
     !Array.isArray(policy.approvers) || !policy.approvers.length || policy.approvers.length > 200 ||
     !policy.approvers.every(ref => typeof ref === 'string' && (['sponsor', 'role:owner', 'role:editor'].includes(ref) || /^person:[^\s:]{1,200}$/.test(ref)))) return false;
 const duration = typeof policy.wait === 'string' && /^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$/.exec(policy.wait);
 if (!duration || policy.wait.endsWith('T')) return false;
 const seconds = Number(duration[1] || 0) * 86400 + Number(duration[2] || 0) * 3600 + Number(duration[3] || 0) * 60 + Number(duration[4] || 0);
 return seconds >= 3600 && seconds <= 30 * 86400;
}

function validDecision(decision, write) {
 if (!fields(decision, ['id', 'classes', 'disposition', 'revision'], ['company_policy']) || !wakeKey(decision.id) ||
     !Number.isSafeInteger(decision.revision) || decision.revision < 1 || !Array.isArray(decision.classes)) return false;
 const expected = write ? ['standard', 'sensitive'] : ['standard'];
 if (decision.classes.length !== expected.length) return false;
 for (const name of expected) {
  const row = decision.classes.find(item => item?.class === name);
  const facts = name === 'standard' ? { measure: 1 } : { measure: 1, kind: 'support-content' };
  if (!fields(row, ['class', 'rule', 'do', 'facts']) || !identifier(row.rule) || !actions.includes(row.do) ||
      !isDeepStrictEqual(row.facts, facts)) return false;
 }
 const company = decision.company_policy;
 if (company !== undefined && !permittedCompanyPolicy(company)) return false;
 const effective = company?.decision === 'hold' ? 'approval' : actions[Math.max(...decision.classes.map(row => actions.indexOf(row.do)))];
 return decision.disposition === effective;
}

export function pendingDraftApproval(result, origin) {
 if (!fields(result, ['resultType', 'requestState', '_meta']) || result.resultType !== 'input_required' ||
     !wakeKey(result.requestState) || !fields(result._meta, [approvalKey, decisionKey])) return null;
 const approval = result._meta[approvalKey], decision = result._meta[decisionKey];
 if (!validDecision(decision, true) || decision.disposition !== 'approval' ||
     !fields(approval, ['id', 'url', 'expires_at']) || !wakeKey(approval.id) ||
     approval.url !== origin + '/agents/approvals/' + approval.id || !Number.isFinite(Date.parse(approval.expires_at))) return null;
 return { id: approval.id, decisionId: decision.id };
}

function approved(receipt, decision, admission, installer) {
 if (!fields(receipt, ['id', 'decision_id', 'approval_id', 'prepared_by', 'approved_by'], ['decision']) ||
     !wakeKey(receipt.id) || !wakeKey(receipt.approval_id)) return false;
 // Base issues a fresh decision ID on replay. The nested decision records
 // the original authorization referenced by the native approval receipt.
 const original = receipt.decision ?? decision;
 if ((Object.hasOwn(receipt, 'decision') && !validDecision(receipt.decision, true)) ||
     original.disposition !== 'approval' || receipt.decision_id !== original.id ||
     (decision.disposition === 'approval' && (original.revision !== decision.revision ||
      !isDeepStrictEqual(original.company_policy, decision.company_policy)))) return false;
 const by = receipt.prepared_by, people = receipt.approved_by;
 const agentId = installer ? installer.identity.agentId : 'edition:' + admission.clientId;
 if (!fields(by, ['agent', 'for', 'label']) || !fields(by.agent, ['id', 'name']) || !fields(by.for, ['id', 'name']) ||
     by.agent.id !== agentId || by.for.id !== admission.principalId ||
     typeof by.agent.name !== 'string' || !by.agent.name.trim() || typeof by.for.name !== 'string' || !by.for.name.trim() ||
     by.label !== by.agent.name + ' for ' + by.for.name || !Array.isArray(people) || !people.length ||
     new Set(people).size !== people.length || !people.every(identifier)) return false;
 if (installer && (installer.execution.decision_id !== receipt.decision_id ||
     (installer.approval !== undefined && (installer.approval?.id !== receipt.approval_id ||
      (Object.hasOwn(installer.approval, 'decisionId') && installer.approval.decisionId !== receipt.decision_id))) ||
     !people.includes(installer.identity.principalId))) return false;
 return (original.company_policy?.approvers ?? []).every(ref =>
  ref === 'sponsor' ? people.includes(admission.principalId) : !ref.startsWith('person:') || people.includes(ref.slice(7)));
}

export function completedDecision(meta, admission, write, installer) {
 if (!fields(meta, [decisionKey], [reviewKey, receiptKey])) return false;
 const decision = meta[decisionKey];
 if (!validDecision(decision, write)) return false;
 if (installer && !Object.hasOwn(meta, receiptKey)) {
  if (installer.approval !== undefined) return false;
  // A retry can carry a fresh outer decision. Its header identifies the
  // persisted execution. On the first send the two must agree.
  if (installer.firstSend && installer.execution.decision_id !== decision.id) return false;
 }
 if (Object.hasOwn(meta, reviewKey)) {
  const review = meta[reviewKey];
  // A completed write can replay its earlier review under today's autonomous policy.
  const reviewed = decision.disposition === 'review' || (write && decision.disposition === 'autonomous');
  return reviewed && !Object.hasOwn(meta, receiptKey) && fields(review, ['id']) && wakeKey(review.id);
 }
 if (Object.hasOwn(meta, receiptKey)) {
  return write && decision.disposition !== 'review' && approved(meta[receiptKey], decision, admission, installer);
 }
 return decision.disposition === 'autonomous';
}
