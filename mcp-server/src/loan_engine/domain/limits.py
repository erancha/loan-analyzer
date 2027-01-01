"""The ranges of a loan and of a scenario the engine prices; a value outside them is refused."""

from decimal import Decimal

from loan_engine.domain.assumptions import PRIME_MARGIN

# A consumer loan owes MIN_PRINCIPAL and runs MIN_TERM months at least. A mortgage's track may be
# far smaller and shorter, since a mortgage taken years ago is often near its end.
MIN_PRINCIPAL = 10000
MIN_MORTGAGE_PRINCIPAL = 1000
MAX_PRINCIPAL = 10000000
MIN_TERM = 6
MIN_MORTGAGE_TERM = 1
# A consumer loan runs for MAX_TERM months at most, and a track of a mortgage for
# MAX_MORTGAGE_TERM.
MAX_TERM = 120
MAX_MORTGAGE_TERM = 360
# The days from a loan's payout to its first payment, when a lender counts them: up to three
# months, the longest a first collection day is put off.
MIN_FIRST_PERIOD_DAYS = 1
MAX_FIRST_PERIOD_DAYS = 92
# The largest part of a planned mortgage at a prime rate, in percent: the Bank of Israel's
# directive 329 keeps the part at a variable rate to two thirds of a housing loan.
MAX_PRIME_SHARE = Decimal("66.66")
MIN_ANNUAL_RATE = 0
MAX_ANNUAL_RATE = 30
# Prime is the Bank of Israel rate plus PRIME_MARGIN, so the lowest spread brings a prime track's
# rate down to the Bank of Israel rate itself.
MIN_PRIME_SPREAD = -PRIME_MARGIN
MAX_PRIME_SPREAD = 20
# A scenario's yearly CPI rise, in percent, and yearly prime rise, in percentage points.
MIN_CPI_PER_YEAR = -5
MAX_CPI_PER_YEAR = 20
MIN_PRIME_PER_YEAR = -5
MAX_PRIME_PER_YEAR = 5
# One dated change of prime, in percentage points.
MIN_PRIME_STEP = -5
MAX_PRIME_STEP = 5
# A movement "as in the last N years" looks back at most ten years, the span the historical replay
# reads for a term of up to 84 months (HISTORY_MONTHS).
MAX_LIKE_LAST_YEARS = 10
