-- Read with the manager's receipt-bound D1 grant. Bind the private original
-- wake key, verified grant id and recorder conversation id. Return counts only.
WITH original AS (
 SELECT g.project_id, g.sponsor, w.conversation_id, o.at, o.result_json, c.outcome
 FROM h2h_draft_work_wakes w
 JOIN agent_door_installer_grants g ON g.id=w.grant_id AND g.job='support-drafts'
 JOIN agent_door_calls c ON c.key=w.wake_key AND c.agent=g.agent AND c.state='done'
 JOIN h2h_agent_operations o ON o.id='agent-draft:'||c.decision_id AND o.tool='happytohelp.drafts.prepare'
   AND o.agent_id=g.agent AND o.sponsor_id=g.sponsor AND o.project_id=g.project_id AND o.target_id=w.conversation_id
 WHERE w.wake_key=?1 AND g.id=?2 AND w.conversation_id=?3
   AND json(g.scopes)=json_array('happytohelp.drafts.prepare') AND g.agent='installer:company-manager'
)
SELECT count(*) AS original_operations, min(o.at) AS original_save_utc_ms,
 count(d.project_id) AS matching_unsent_slots,
 (SELECT count(*) FROM messages WHERE conversation_id=?3) AS public_and_internal_messages,
 sum(json_extract(o.outcome,'$.result.persisted_draft_delta')) AS persisted_draft_delta,
 sum(json_extract(o.outcome,'$.result.delivery_delta')) AS delivery_delta
FROM original o LEFT JOIN macro_drafts d ON d.project_id=o.project_id AND d.conversation_id=o.conversation_id
 AND d.actor_id=o.sponsor AND coalesce(d.draft_id,d.usage_id)=json_extract(o.result_json,'$.draft_id')
 AND d.reply_type='public' AND length(trim(d.content))>0
