-- Deletes every record of one person, or of everyone, so their next sign-in is a first visit: their
-- checks with the options, awaiting offers, recommendations, taken loans, rolling plans, mortgage
-- plans and tracks, event logs and LangGraph checkpoints under them, their monthly finances, and
-- the kept times of deleted checks, which the message limit counts. Their model calls stay in
-- model_calls, since the money was spent. -v person=<account id> names the person; -v person='*'
-- means everyone. One transaction, so a failure deletes nothing. sql-helper.sh --reset and
-- --reset-all run this file.
BEGIN;
CREATE TEMP TABLE gone ON COMMIT DROP AS
  SELECT id FROM checks WHERE :'person' IN ('*', user_id);
DELETE FROM recommendations WHERE check_id IN (SELECT id FROM gone);
DELETE FROM rolling_recommendations WHERE check_id IN (SELECT id FROM gone);
DELETE FROM taken_loans WHERE check_id IN (SELECT id FROM gone);
DELETE FROM rolling_checks WHERE check_id IN (SELECT id FROM gone);
DELETE FROM awaiting_offers WHERE check_id IN (SELECT id FROM gone);
DELETE FROM candidate_loans WHERE check_id IN (SELECT id FROM gone);
DELETE FROM mortgage_tracks WHERE check_id IN (SELECT id FROM gone);
DELETE FROM mortgage_plans WHERE folder_id IN (SELECT id FROM gone);
DELETE FROM check_events WHERE check_id IN (SELECT id FROM gone);
DELETE FROM checkpoint_writes WHERE thread_id IN (SELECT id FROM gone);
DELETE FROM checkpoint_blobs WHERE thread_id IN (SELECT id FROM gone);
DELETE FROM checkpoints WHERE thread_id IN (SELECT id FROM gone);
DELETE FROM checks WHERE id IN (SELECT id FROM gone);
DELETE FROM person_finances WHERE :'person' IN ('*', user_id);
DELETE FROM deleted_event_times WHERE :'person' IN ('*', user_id);
COMMIT;
