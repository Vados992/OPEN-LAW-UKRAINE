-- Apply only inside an isolated restore before reconnecting ANY network or application.
BEGIN;
DO $$
BEGIN
 IF current_database() NOT LIKE 'olu_drill_%' AND current_database() NOT LIKE 'olu_restore_%' THEN
   RAISE EXCEPTION 'Isolated recovery database required';
 END IF;
 IF EXISTS(SELECT FROM staff_accounts) OR EXISTS(SELECT FROM staff_sessions)
    OR EXISTS(SELECT FROM citizen_sessions) OR EXISTS(SELECT FROM dossiers)
    OR EXISTS(SELECT FROM feed_optins) OR EXISTS(SELECT FROM subscriptions) THEN
   RAISE EXCEPTION 'Unexpected identity or journal data';
 END IF;
END $$;
UPDATE approvals SET status='withdrawn',changed=now() WHERE status IN ('published','draft');
UPDATE verified_edges SET status='withdrawn',decided=now() WHERE status IN ('published','draft');
-- Close the gap for a hold imposed after the backup. Never auto-release restored texts.
INSERT INTO holds(reg,sha,reason) SELECT reg,sha,'Recovery reconciliation required' FROM versions ON CONFLICT DO NOTHING;
INSERT INTO audit(actor,action,object_id) VALUES('operator','quarantine',current_database());
DO $$
BEGIN
 IF EXISTS(SELECT FROM approvals WHERE status='published') OR EXISTS(SELECT FROM verified_edges WHERE status='published')
    OR EXISTS(SELECT FROM versions v LEFT JOIN holds h USING(reg,sha) WHERE h.reg IS NULL)
    OR NOT EXISTS(SELECT FROM sections) THEN
    RAISE EXCEPTION 'Recovery validation failed';
 END IF;
END $$;
COMMIT;
SELECT count(*) AS quarantined_versions FROM holds;
