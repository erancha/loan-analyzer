-- The model's spend over the last :'since' (an interval such as '6 hours'), one row per UTC day
-- and kind of call, separated by |: the day, the kind, the calls, the tokens billed at the input,
-- cache-read and cache-write prices, the output tokens, the reasoning tokens among them, and the
-- dollars. docker-helper.sh --costs runs this file and lib/docker_helper.py prints the table.
SELECT to_char(created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD'), kind, count(*),
       sum(input_tokens), sum(cache_read_tokens), sum(cache_write_tokens), sum(output_tokens),
       sum(reasoning_tokens), sum(cost)
FROM model_calls
WHERE created_at > now() - :'since'::interval
GROUP BY 1, 2
ORDER BY 1, 2;
