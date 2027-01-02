-- Dedicated OLU database. Only the migration job runs as its bootstrap owner.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON SCHEMA public FROM olu_web, olu_worker;
GRANT USAGE ON SCHEMA public TO olu_web, olu_worker;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM olu_web, olu_worker;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM olu_web, olu_worker;
GRANT SELECT ON schema_versions, operations, acts, versions, sections, queue, changes,
 proceedings, votes, snapshots, catalogue, vote_queue, receipts, source_state, floor_votes,
 agenda_items, mandategroups, sponsors, bill_cases, amendments, motion_links, change_log,
 deputies, fractions, citations, bill_index, batch_state, mandates, archive_issues,
 old_act_ids, member_initiatives, context_index, withheld_counts TO olu_web, olu_worker;
GRANT INSERT, UPDATE, DELETE ON operations, acts, versions, sections, queue,
 proceedings, votes, snapshots, catalogue, vote_queue, receipts, source_state, floor_votes,
 agenda_items, mandategroups, sponsors, bill_cases, amendments, motion_links,
 deputies, fractions, citations, bill_index, batch_state, mandates, archive_issues,
 old_act_ids, member_initiatives, context_index, withheld_counts TO olu_worker;
GRANT INSERT ON change_log TO olu_worker;
GRANT USAGE ON SEQUENCE receipts_id_seq, change_log_sequence_seq TO olu_worker;
GRANT INSERT ON changes TO olu_web, olu_worker;
GRANT USAGE ON SEQUENCE changes_id_seq TO olu_web, olu_worker;
GRANT SELECT, INSERT ON reviews, approvals, holds, audit, verified_edges, release_artifacts TO olu_web;
GRANT UPDATE(state,closed,decision) ON reviews TO olu_web;
GRANT UPDATE(status,reviewer,changed) ON approvals TO olu_web;
GRANT UPDATE(status,decided) ON verified_edges TO olu_web;
GRANT DELETE ON holds TO olu_web;
GRANT USAGE ON SEQUENCE audit_id_seq TO olu_web;
GRANT INSERT(reg,priority), UPDATE(priority) ON queue TO olu_web;
GRANT SELECT, INSERT, UPDATE, DELETE ON dossiers, feed_optins TO olu_web;
GRANT SELECT, INSERT, DELETE ON staff_sessions, citizen_sessions TO olu_web;
GRANT SELECT, UPDATE(last_step, failures, locked_until) ON staff_accounts TO olu_web;
-- Maintenance without granting the import process access to private rows.
CREATE OR REPLACE FUNCTION public.olu_expire() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
 DELETE FROM public.staff_sessions WHERE expires<=now();
 DELETE FROM public.citizen_sessions WHERE expires<=now();
 DELETE FROM public.dossiers WHERE created<=now()-interval '30 days';
END $$;
REVOKE ALL ON FUNCTION public.olu_expire() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.olu_expire() TO olu_worker;

GRANT SELECT ON ballot_revisions TO olu_worker, olu_web;
GRANT INSERT ON ballot_revisions TO olu_worker;
GRANT USAGE ON SEQUENCE ballot_revisions_id_seq TO olu_worker;
