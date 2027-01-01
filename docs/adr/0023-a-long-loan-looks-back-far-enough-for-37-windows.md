# 0023. The worst case replays ten years, and further back for a loan longer than 84 months

- Status: Accepted
- Date: 2027-01-01

## Context

ADR 0002 set the worst case as a replay of every historical window as long as the loan's term
that starts in the last 120 months, so it names a period a borrower recalls. The longest consumer
loan was 84 months, which has 37 windows in that span. Banks publish all-purpose loans with no
collateral over up to 120 payments, and people asked to price them. In a 120-month span a
96-month loan has 25 windows and a 120-month loan one, so its worst case would be whatever the
single last ten years held.

## Decision

A consumer loan runs up to 120 months (`MAX_TERM` in `domain/limits.py`). Windows start within a
lookback that ends at the latest month of the history: the last 120 months (`HISTORY_MONTHS`) for
a term of up to 84 months, and for a longer term the months 37 windows take
(`LONG_TERM_WINDOWS`), which is the term plus 36, at most 156 months. The worst window is
reported with its start and end months, beside the range across all windows; a balloon due is
reported apart from the recurring payment. A term longer than the history in its lookback raises
`NoHistoryWindowError`, naming the lookback.

## Consequences

- A loan of up to 84 months is replayed over the same windows as under ADR 0002, so no worst case
  shown before changes.
- A longer loan's worst case rests on 37 windows, the fewest a shorter loan has, and may name a
  period up to 13 years back; the page states the years the periods lie within.
- A spike older than a loan's lookback does not count, so the worst case is a stress test on
  recent experience, not on the full record.
- A replay costs the same at every term above 84 months: 37 schedules a track.
