-- One check's stored events in seq order, as the recording demo.html replays: {"events": [...],
-- "source": null, "tracks": [...], "earlier": ...} with each event's seq, type and data, the
-- frames the page's event stream carries. "tracks" holds, for a mortgage folder, each track loaded
-- in it as {"id", "events"}, oldest first, and is empty for any other check. "earlier" holds the
-- check of the earlier variable the same way, as {"events", "tracks"}: a finished folder the demo
-- lists from its start; null when the variable is empty. The owner's account ID stays out, and so
-- does message.counted, the one stored event the page does not listen to. No row when the check
-- has no events. For a clone, set "source" by hand to {"sharedThroughSeq": <the last copied
-- event's seq>}, and the demo lists the source beside it. sql-helper.sh --demo-check runs it.
WITH recorded AS (
  SELECT check_id,
         json_agg(json_build_object('seq', seq, 'type', type, 'data', data) ORDER BY seq) AS events
  FROM check_events
  WHERE type <> 'message.counted'
  GROUP BY check_id
),
whole AS (
  SELECT recorded.check_id,
         recorded.events,
         COALESCE(
           (SELECT json_agg(json_build_object('id', track.id, 'events', loaded.events)
                            ORDER BY track.created_at)
            FROM mortgage_plans AS plan
            JOIN mortgage_tracks AS placed ON placed.plan_id = plan.id
            JOIN checks AS track ON track.id = placed.check_id
            JOIN recorded AS loaded ON loaded.check_id = track.id
            WHERE plan.folder_id = recorded.check_id),
           '[]'::json) AS tracks
  FROM recorded
)
SELECT json_build_object(
         'events',
         whole.events,
         'source',
         NULL,
         'tracks',
         whole.tracks,
         'earlier',
         (SELECT json_build_object('events', earlier.events, 'tracks', earlier.tracks)
          FROM whole AS earlier
          WHERE earlier.check_id::text = :'earlier'))
FROM whole
WHERE whole.check_id::text = :'check';
