-- One row per person the agent holds records of, most recently active first: the Google account
-- ID the records are keyed by, the number of checks and the time of the latest record. The kept
-- times of deleted checks count as records, since the message limit counts them and a reset
-- deletes them. The agent keeps no email address, so a person is found by when they were active.
-- sql-helper.sh --people runs this file.
SELECT user_id AS account_id,
       count(*) FILTER (WHERE kind = 'check') AS checks,
       max(at) AS last_activity
FROM (
  SELECT user_id, 'check' AS kind, created_at AS at FROM checks
  UNION ALL
  SELECT user_id, 'event', created_at FROM check_events
  UNION ALL
  SELECT user_id, 'deleted event', created_at FROM deleted_event_times
) records
GROUP BY user_id
ORDER BY last_activity DESC;
