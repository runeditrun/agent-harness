-- Use the native installer's claimed-owner, import-custody and factor rules.
WITH eligible AS (
  SELECT owner.id, owner.project_id FROM h2h_agent_sponsor_owner owner
  WHERE owner.email = ?1 AND owner.email <> ''
    AND NOT EXISTS (
      SELECT 1 FROM h2h_import_door_claim claim WHERE claim.installation_id = ?2
        AND (claim.owner_id <> owner.id OR claim.project_id <> owner.project_id)
    )
    AND (
      EXISTS (SELECT 1 FROM user_factors factor WHERE factor.user_id = owner.id AND factor.confirmed_at IS NOT NULL)
      OR NOT EXISTS (
        SELECT 1 FROM project_settings settings, json_each(settings.settings_json, '$.two_factor_roles') role
        WHERE settings.project_id = owner.project_id AND role.value = 'owner'
      )
    )
), policy AS (
  SELECT envelope, local_paused FROM agent_door_state WHERE id = 1
)
SELECT CAST((julianday('now') - 2440587.5) * 86400000 AS INTEGER) AS observed_at,
  (SELECT envelope FROM policy) AS envelope,
  (SELECT local_paused FROM policy) AS local_pause,
  EXISTS (SELECT 1 FROM bs_settings WHERE singleton = 1 AND stopped = 1) AS active_stop,
  (SELECT count(*) FROM eligible) AS sponsor_matches,
  (SELECT project_id FROM eligible) AS workspace, (SELECT id FROM eligible) AS sponsor
