# Domain rules

This document details the formulas and policy numbers behind the loan engine's part of
[Architecture](architecture.md#the-loan-engine).

All money is `decimal.Decimal`. Internal calculations do not round; values are rounded to
agorot (0.01, ROUND_HALF_UP) only where they leave the server.

## Schedule

`schedule(track, annual_rates, monthly_inflation)` produces one row per month for one track. It
takes one nominal annual rate (percent) per month, so a flat rate, a prime path and a stressed
path all use the same code. Inflation is read only for CPI-linked tracks.

For month k of n, with m = n - k + 1 months remaining (including k), balance B at the start of
the month and r = annual rate / 1200:

- Interest: `B * r`
- Principal: `payment - interest`
- Closing balance: `B - principal`

The payment is recomputed every month from the current balance, remaining months and rate, so a
rate change takes effect in the next payment and the schedule still ends at zero.

### Methods

- Equal payments (`spitzer`): `payment = B * r / (1 - (1 + r)^-m)`; at `r = 0` it is `B / m`.
- Equal principal (`equal_principal`): `payment = B / m + B * r`; payments fall every month.
- Balloon (`balloon`): `payment = (B - L / (1 + r)^m) * r / (1 - (1 + r)^-m)`, where L is the
  balloon still owed at the end; at `r = 0` it is `(B - L) / m`. The monthly payments leave L
  outstanding, and the last month's payment also clears it. L may be the whole principal: the
  monthly payment is then the interest alone, `B * r`, and the principal is repaid at the end.

### Grace period

A track may open with a grace period of `grace_months` months in which only the interest is paid:
`payment = B * r`, the principal part is 0 and the balance is not repaid. The term includes these
months: 60 months with 12 of grace is 12 interest-only payments, then 48 by the track's method,
which works from the remaining balance and months. The grace period is below the term, and a
balloon track has none.

### A first period counted in days

A lender pays a loan out on one day and collects its first payment on another, and charges the
first payment's interest for the days between them. A track that names those days
(`first_period_days`, 1 to 92, on `Track` in `domain/models.py`) repays in month 1 the principal
a whole month would, with interest of `B * annual_rate / 100 * days / 365` in place of `B * r`.
Every later month charges a twelfth of the annual rate. Only a taken loan's track names the days
([A taken loan](#a-taken-loan)); an offer is priced with a whole first month.

### CPI linkage

For a linked track, in month k the balance is multiplied by `1 + inflation[k-1]` before the
payment is computed, grace months included, and the balloon L is multiplied by the same factor.
L therefore equals the original balloon times the cumulative index to month k, and the final
payment repays the indexed balloon. With zero inflation the schedule equals the unlinked one.

### Fees and the last month

- The monthly fee is added to each month's payment and does not touch interest or balance.
- The one-time fee is added once to the total paid and appears in no month's payment.
- In the last month the payment also clears any remaining balance (the balloon and rounding
  residue), so the closing balance is exactly 0.

### Totals

`first_payment` is the first row's payment and `total_paid` the sum of all payments plus the
one-time fee. For a balloon track, `balloon_due` is the part of the last payment that clears the
balloon on top of that month's recurring payment: the original balloon for an unlinked track, the
indexed one for a linked track. `max_payment` is the largest recurring payment, the last one
counted without `balloon_due`, since the balloon is a planned one-off sum rather than a monthly
burden. For other tracks `balloon_due` is absent and `max_payment` is the largest payment.
`payment_after_grace` is the payment of month `grace_months + 1`, absent with no grace period.

### The schedule a person reads

The page's repayment schedule of an option re-divides each engine row, which the agent does in
`application/schedule_table.py`:

- A month's principal is how far the balance fell: the previous balance (the loan amount for the
  first month) minus this month's balance. The principals therefore sum to the loan exactly.
- A month's interest is the engine's interest plus its principal, minus that principal. For a
  linked track this moves the month's indexation, `balance + engine principal - previous
  balance`, into the interest column, headed "ריבית והצמדה". For an unlinked track it moves at
  most the agora the engine's separate rounding of interest and principal left between them.
- A month's principal is negative when a linked balance grew more from the CPI than the payment
  repaid.
- The payment and balance are the engine's, each rounded to the agora.

The totals row holds the option's stored figures rather than sums of rows: the payments total is
`total_paid`, the principal total the loan amount, and the interest total `total_paid - principal -
one-time fee - monthly fee × months`. Because each row is rounded separately, the rows' payments
can differ from `total_paid` by agorot.

Every row charges a whole month of interest. A lender charges its first payment for the days from
the day it pays the loan out to its first collection day, so that payment differs from the first
row; a line under the table says so.

## Historical replay

`simulate(track, history)` prices a track on a base path and replays it against every historical
window as long as its term. The constants live in `domain/assumptions.py`.

### Base path

The base path gives today's payment and the expected total cost. The rate is held flat at today's
value: the fixed rate, or the current Bank of Israel rate + 1.5 + the track's spread for a prime
track. The spread runs from -1.5, prime minus its whole margin, which leaves the Bank of Israel rate
itself, up to 20. A CPI-linked track is indexed by 2% a year, `(1.02)^(1/12) - 1` per month, the
middle of the Bank of Israel's 1-3% inflation target.

The base path is the engine's default scenario (`DEFAULT_SCENARIO`): the CPI rising 2% a year and
prime unchanged. `price(track, history, scenario)` builds the path of any scenario the same way.

### Scenarios

A scenario is a future the person names, held for the whole loan: `cpi_per_year`, how much the CPI
rises each year in percent (−5 to 20), and `prime_per_year`, how much prime rises each year in
percentage points (−5 to 5). A value the person does not name keeps the default. The CPI's yearly
rise is indexed monthly, `(1 + cpi_per_year/100)^(1/12) - 1`; the Bank of Israel rate, and prime
with it, moves by a twelfth of `prime_per_year` more each month from today's, floored at zero as
in a window. So a CPI rise moves a linked track, a prime rise a prime track, and a fixed unlinked
track moves with neither. A movement may instead be given as the last N years (1 to 10,
`cpi_like_last_years`, `prime_like_last_years`), and `resolved` turns it into its yearly figure
from the latest history: the CPI's compounded rise over those months, taken to a yearly rate, and
prime's change over them divided by the years, each to a hundredth. A scenario is never replayed
against the windows: `simulate_scenario` prices the scenario alone, and `simulate_loan` keeps the
base path and the windows.

Prime may also move in dated steps (`price_on_steps` of `domain/history.py`, the engine's
`simulate_prime_steps`). A step is a month of the loan and a number of percentage points (−5 to 5):
from that month's payment to the loan's last, the Bank of Israel rate, and prime with it, stands
that much from today's, the steps adding up and the rate floored at zero as in a window. The CPI
rises as on the base path. The payment of every month is computed from the balance left, the
months left and that month's rate, so the payment changes in a step's month and holds until the
next. A fixed track is priced as it is.

### Windows

A window is a run of consecutive months of history as long as the term. Windows start only
within a lookback that ends at the latest month of the series, so the period moves forward with
the data. For a term of up to 84 months the lookback is the last 120 months (`HISTORY_MONTHS`).
A longer term looks back as far as 37 windows need (`LONG_TERM_WINDOWS`), the term plus 36
months, so a 120-month track looks back 156 months. Every month in the lookback that still has
the whole term of history after it starts one window: a 48-month track has 73 windows, and a
track of 84 months or more has 37. When the term is longer than the history in its lookback,
`NoHistoryWindowError` names the term and the months available.

What a window moves depends on the track:

- Prime, unlinked: the rate only.
- Fixed, CPI-linked: inflation only; the rate stays fixed.
- Prime, CPI-linked: both, month by month as they moved together in the window.
- Fixed, unlinked: nothing can change, so there is no replay and no worst case.

A track marked as a mortgage track is not replayed either, whatever its rate: it may run for 30
years, three times the history replayed, so no window says what its worst case is. It is priced
on today's calculation and on a scenario the person names.

### Changes, not levels

Month k of the window starting at month s uses the Bank of Israel rate

`max(current + (boi[s+k] - boi[s]), 0) + 1.5 + spread`

so the replay applies the window's rate **changes** to today's rate on the same schedule: if the
rate rose 4.65 points over 2022-2023, the replayed rate rises 4.65 points from today's. Replaying
levels would price a loan taken today at whatever rates a past decade happened to have, which
says nothing about the risk of today's loan. Inflation is applied as the window's actual monthly
CPI change, since a month's inflation is already a change.

A historical decrease larger than today's rate would push the replayed rate below zero; the Bank
of Israel rate is floored at 0 instead.

### Worst window and ranges

The worst window is the one with the highest peak recurring payment, the earliest one on a tie:
the peak payment is what the person must be able to pay every month. Its start and end dates are
the first and last historical months the replay took its rate changes and inflation from. Each
window also reports its own `balloon_due`, which for a linked track grows with that window's
inflation. The outcome also holds the range of peak recurring payments and of total paid across
all windows, and the number of windows.

### Why the last ten years

Both series reach back to 1994, but the risk figure has to be one a person believes. A worst
case named after a period the person lived through, such as the 2022 rate rise, is taken
seriously; one named after the early 2000s reads as a story about a different economy and is
dismissed. Ten years also keep out the 1990s, when inflation ran near 10% a year under a
different monetary regime. An 84-month track still has 37 windows in the ten years. A longer
track would have fewer, down to one at 120 months, and a worst case taken from a handful of
windows says little; so it looks back as far as 37 windows need, 13 years at the longest term
([ADR 0023](adr/0023-a-long-loan-looks-back-far-enough-for-37-windows.md)).

## Policy

The limits and searches below are what the agent's term card, ceiling check and remedies rest
on. Their values are constants in `domain/assumptions.py` and `domain/limits.py`. The engine
prices a consumer loan of 10,000 to 10,000,000 ₪ and a term of 6 to 120 months, for every purpose;
a car loan may run past the usual 60 months, as a bridging loan does.

A track of a mortgage, loaded into a mortgage folder from a plan or from a payoff statement, is a
check that prices one track, the whole amount on one rate. Its tracks are marked `mortgage`, and for
them:

- the term runs from 1 to 360 months (`MIN_MORTGAGE_TERM`, `MAX_MORTGAGE_TERM` in
  `domain/limits.py`), and the term searches below run up to 360 in place of 120, still starting
  at 6 months;
- the principal starts at 1,000 ₪ (`MIN_MORTGAGE_PRINCIPAL`), since an existing mortgage often
  holds a small track near its end; a loan with any mortgage track takes this minimum;
- no worst case is calculated;
- a fixed rate is compared with the Bank of Israel's average rate on new housing loans at a
  fixed rate, the unlinked average (4.62% in 2026-08) for an unlinked track and the CPI-linked
  one (3.29%) for a linked track; an unlinked prime track is compared with today's prime plus
  the average margin over prime that an admin enters
  ([Market data](market-data.md#the-entered-prime-margin)), and gets no comparison while none
  is entered, as a linked prime track never does;
- the examples are two fixed tracks, one unlinked and one linked to the CPI, each at the average
  of its kind, and the term and loan searches below price the unlinked one alone.

### The payment ceiling

The payment ceiling is the only figure the engine derives from the person's finances, and it is
optional: a person may state a ceiling instead, or give none. `domain/affordability.py` holds the
formula, and an import-linter contract keeps the loan arithmetic (`policy`, `history`,
`schedule`, `readings`) from importing it. It takes two monthly figures: net fixed income, which
includes the variable income that arrives even in a weak month, and fixed expenses, which include
the payments on existing loans. The ceiling is the lower of two caps, never below 0:

- 30% of the net fixed income: the share of income a single loan payment may take.
- 50% of the net fixed income minus the fixed expenses: half of what remains after the fixed
  costs, so the other half stays for variable spending and shocks.

The result carries both caps with their shares, and names which cap applied (income share on a
tie) and whether nothing is left. For 12,000 ₪ of income and 6,000 ₪ of expenses the caps are
3,600 and 3,000, so the ceiling is 3,000 ₪. The agent hands the two caps to the model at every
call, and the first recommendation's message shows the person the calculation.

### Fits the ceiling

An option fits a ceiling when its highest recurring payment in today's calculation is at or below
the ceiling itself: there is no safety margin. The payment and the ceiling are compared in whole
shekels, each rounded half up as every text states them (`within_ceiling`): 1,581.76 ₪ fits a
ceiling of 1,581.50 ₪, both stated as 1,582 ₪, and passes one of 1,581.49 ₪ by 1 ₪. The agent, the
page and the engine's searches for a term and for a loan's size all compare this way. Today's
calculation is at today's rates, with the
inflation it assumes for a linked track, whose payment therefore rises in it. A balloon is paid
once at the end, so it is not counted: a balloon on the whole principal fits by its interest
payment. A grace option fits by its highest recurring payment too, which falls after the grace
period. Each option is judged on its own.

The worst historical window informs the person and decides nothing: the card shows its payment
beside every option whose payment can move, in bold when it is more than 10% above the payment
today, and no term, recommendation or remedy is chosen by it. A person told "up to 1,000 ₪" reads
the payment lenders quote, and a term chosen against a 2022-size rate rise would cost them
interest for a case they did not ask about.

### Typical tracks

Before the person has real offers, three example tracks illustrate the loan (two for a
mortgage, above). Two are typical
tracks, what most consumer lenders (banks, credit-card companies, car financiers) offer, priced
from the Bank of Israel's published average rate on new unindexed household consumer loans, for
its latest month:

- Fixed, unlinked, at that average rate.
- Prime, unlinked, with a spread equal to that average minus the prime in effect in the same
  month (2026-08: 7.9% - 5.0% = 2.9%).

The series mixes fixed and variable rates and has no split between them, so the same average
prices both kinds. No published series covers CPI-linked consumer loans. The third example is the
kind of loan a pension, provident or study fund gives its members against their savings: fixed at
4% a year, linked to the CPI (`PENSION_FUND_RATE` in `domain/assumptions.py`). A large Israeli
pension fund publishes 3.5% or 4% plus the CPI, depending on underwriting, for up to 84 months
and up to 30% of the fund's balance; the example takes the upper end, so it never promises the
better underwriting result. It shows a person with such a fund what to ask it, and its card's
range replays the CPI history for a linked track.

All three are equal-payment (spitzer) tracks without fees, at the check's principal and term.
They are examples, which illustrate a loan before any lender has quoted one; nobody can take
them. They are saved as options only when the person asks for them. The first real offer
saved on a check, or the first offer that awaits its lender, deletes its examples, with a
recommendation that names one, and no example is saved while the check holds an offer of its loan
amount or an awaiting offer. From then on offers are compared only with each other, so no offer
is ever measured against an example. The term card's proposal and the searches below price the
two typical tracks alone, without saving them, since they are what most lenders offer; the
pension fund example is priced at the check's term, and when its payment passes the ceiling
the card says so as for any option.

### The price of an offer

A payment that fits the ceiling says only that the person can carry it, not that the loan is a
good one, so every real offer is shown with its price, worked out in code and never by the model:

- **Interest cost**: the total paid on the base path minus the principal (`Option.interest_cost`
  in `backend/src/loan_agent/domain/models.py`), so fees and, for a CPI-linked loan, the CPI's
  rise on the base path are in it. Prime + 6% on 45,000 ₪ over 60 months, at a prime of 4.75%,
  pays 58,368 ₪ in total: about 13,368 ₪ over the principal.
- **Rate today against the market**: the rate the loan charges in its first month (`rate_today`
  in `domain/history.py`: the fixed rate, or today's prime plus the spread) against the Bank of
  Israel's average rate on new unindexed household consumer loans, the same average the typical
  tracks are priced at. An unlinked rate within 0.25 percentage points of the average is similar
  to it (`SIMILAR_RATE_POINTS` in `domain/assumptions.py`); further off it is above or below
  (`rate_against_market` in `domain/policy.py`). In the example, 10.75% is above 7.9%.
- A CPI-linked rate is on top of the CPI, so setting it against an unlinked average would compare
  unlike rates: it is stated as "4% מעל המדד", with no comparison.
- A mortgage track is set against the average of mortgage tracks of its kind instead
  (`market_average` in `domain/policy.py`), a linked one against the linked average, and an
  unlinked prime track against today's prime plus the entered average margin. A prime track
  with no margin entered, or linked to the CPI, states its rate alone.

`simulate_loan` returns each track's rate today, its comparison and its average with the average's
month, and the agent stores them with the option's figures. An option saved before the engine
reported them has no rate line; its interest cost is still shown.

### A rate that changes

Some fixed mortgage tracks hold their rate for a few years, often five, and then change it to a
rate not known today; many of them are linked to the CPI. A fixed mortgage track, linked or
unlinked, may name the month of that change (`rate_changes_after_months` on `Track` in
`domain/models.py`), which must fall within its term: from 1 to one month below `term_months`.

- The engine prices the whole term at today's rate, as for any fixed track, and reports the
  months up to the change apart (`until_change` of `simulate_loan`): what is paid over them and
  the balance left when the rate changes.
- Its total repaid assumes today's rate holds to the end, which is no forecast, so the text
  summary of such a track gives the amount paid up to the change and the balance then, names no
  total, and ends with "rate changes after N months; the cost after that is unknown"; the loan's
  total is stated as what is repaid if every rate held to the end.
- A CPI-linked track whose rate changes is set against the average of new linked housing loans
  whose rate changes: the published average base rate plus the published average margin
  (`market_average` in `domain/policy.py`). No such average is published for an unlinked track
  whose rate changes, so it gets no market average and no comparison.

### A mortgage folder

A check may stand for the person's whole mortgage rather than for one loan: a mortgage folder. Only
a check not yet under way becomes one, a check with no loan and no message of the person's but those
that built a rolling plan in the chat; figures typed on its finances panel do not count as either. A
folder never holds a loan: the opening card, the model's `set_loan`, and every tool that needs the
loan refuse it, and the model is told the check is a folder rather than asked for an amount. The
tracks loaded into it, from the plan form or from an uploaded payoff statement, load as below, each
as a check of its own; tracks load in a folder only. The model loads none: asked about a mortgage
the person holds, it says how to upload the statement. A mortgage comes from one bank, so a folder
holds one bank's tracks: the first bank a loaded track names becomes the folder's lender, and tracks
that name two banks, or a bank other than the folder's, are refused with no check created. A check
stays a folder, and a copy of it, made in the app or by `sql-helper.sh --clone`, is one too, with
the same lender.

A question in a folder about refinancing its tracks to the market's average is answered by the
agent's `refinance_at_average`. A track is compared only when the engine called its rate above the
average on new tracks of its kind: fixed unlinked, fixed and linked to the CPI, or prime at the
entered average margin. Code prices that track at the average over its months left and gives the
difference in the total paid, each total rounded to the shekel first, per track, and for all of
them the sum of those differences, so the column adds up. The first payment of the whole mortgage,
today and with those tracks at the average, adds the tracks' exact payments and rounds the sum
(`plan_totals` of `domain/models.py`), the one way a folder's totals are added: the checks list
and the model's `tracks_total` and `sum_tracks` add the same way, so a total may be 1 ₪ above
the sum of its rounded rows. A prime
track has no average while no margin is entered, and an unlinked track whose rate changes has no
average of its kind, so neither is compared. A linked track whose rate changes has no known total
past the change, so it is compared up to the change (`_changing_rate_row` in
`application/check_tools.py`): its difference is what is paid over those months plus the balance
left at the change, at its rate, less the same sum at the average, each sum rounded to the shekel
first. Its payment at the average and its difference count in the mortgage's totals beside the
other tracks', and the row names the month of the change, counted from today. The track is priced
again for the comparison, since its stored price may predate the average of its kind. In a folder
planned from a bank's offer the same figures weigh the offer against the averages, with the same
rule for which track is compared. A prime track
loaded before a margin was entered is priced again the first time its folder is read after one is
(`open_tracks` in `application/check_tools.py`), and its check keeps that price. Every difference is
an estimate at the average rate, before the early repayment fee and any other cost of refinancing,
and the model is told to say so, and to call it a saving only in the same sentence as the words
that it is before the early repayment fee; the table heads the column "חיסכון בסך התשלומים",
under a line of fine print that says the figures are such an estimate. In a folder planned from a
bank's offer it is a difference only, in the model's words and in the table's heading. The
model answers in a few sentences and offers the comparison as a table; on a yes, or when the person
asks for a table, the same comparison reaches the page as a table whose every figure is code's, and
the model, which then receives none of them, writes a sentence or two beside it. A comparison asked
for again with the same figures leads to the latest table rather than draw it twice.

### Loading an existing mortgage track

A mortgage the person already holds loads from its payoff statement, up to 12 tracks at once.
`CheckTools.add_mortgage_tracks` takes each track's figures as the statement's reader gave them
and the person confirmed them, and code computes every figure below from them, loading each track
as a mortgage track that starts today (`application/loaded_tracks.py`):

- Amounts and rates are read as the bank prints them, with the ₪ and % signs, spaces and
  thousands commas dropped: `118,511.28 ₪` is 118,511.28 and `4.270000%` is 4.27.
- The amount is the principal still owed plus the linkage the bank adds to it (118,511.28 +
  23,268.87 = 141,780.15). Interest accrued since the last payment is not part of it.
- The term is the months left when the text gives them, else the months from the month after
  today through the end month, inclusive: on 2026-12-18 an end of 2038-12 gives 144, and an end
  of 2026-12 gives none, so the track has ended.
- A prime track's margin is the one the text gives, else its rate today less today's prime.
- A rate fixed between change dates is a fixed track at today's rate whose rate changes after
  the months from the month after today up to the change month (2030-01 gives 36). A change
  month that is not after the month after today is refused; one at or past the end of the term
  leaves an ordinary fixed track.
- Every track is repaid in equal payments, with no fees, under the bank the text names for any of
  its tracks, else the folder's lender, or `הבנק שלי` when neither names one.

The model names each track's lines with the track, whole lines copied from the message together
with the lines every track shares (the bank's name, a table's header). A named line matches a line
of the message when the two are equal once direction marks (U+200E, U+200F, U+202A to U+202E) are
removed, every run of whitespace is one space, and the ends are stripped. The track's lines are
the person's own matched lines, as they wrote them, in the message's order, each once; a line may
belong to several tracks, and a message of one line is every track's. Every track's lines are
matched before any track is priced: a track with no line, or with a line that matches none (a
changed figure, part of a line), refuses the whole call, naming the track and the line, and no
check is created.

A track is not loaded, and is named with its reason, when a figure it needs is missing (its rate or
margin, the amount owed, the end month or months left, or the change month of a changing rate), when
it has ended, when its amount falls outside 1,000 to 10,000,000 ₪, its term passes 360 months, its
fixed rate falls outside 0% to 30% or its margin outside -1.5 to 20, when the engine refuses it, or
when building its check is refused (`failed`; that check is deleted and the other tracks are still
loaded). Each other track becomes a check of its own: the loan with the mortgage purpose, the months
left as its confirmed term, and the track as the lender's offer, marked as the person's existing
loan (`existing` on the option); code then evaluates it as any check with one offer. The new check's
conversation opens with the track's own lines of the person's message, not counted against their
messages, so its model can answer about every figure the statement gives of that track, such as
accrued interest or early-repayment fees, and not only those the track was priced from; its
`track.loaded` names the check the message was sent in. When the text
gives the bank's next payment and code's first payment differs from it by more than 1% of it, the
new check's opening line shows both, so the person checks what was read.

A payoff statement prints each track's last charge, and its card marks a track whose printed payment
is not the one code computes. On a track not linked to the CPI the two agree within 1 ₪. On a linked
track they agree within 1% of the printed payment, since the index has moved since that charge. The
engine charges a twelfth of the annual rate every month, while a bank charges a prime track by the
days of the month charged, at the annual rate over 365. So a prime track's printed payment is also
compared, within the same 1 ₪, with the payment at the rate of each of the two months before the
statement's own: the annual rate times 12 times the month's days over 365, to six decimal places. A
statement with no date gets the first comparison alone.

A misread figure is corrected in the track's own check with the chat's usual tools. No lender is
asked about an existing loan, so a new amount or term prices it again in place, under the same
option, where a lender's offer would wait for its lender's answer; a term down to 1 month (the
mortgage terms above) keeps a track near its end at its months left. A track whose rate changes
takes only a term longer than the months to its change, which the engine enforces. A corrected
track saved in place of the existing loan is the existing loan, and keeps the months to its
change when the correction leaves them out.

### A planned mortgage

`planned_tracks` in `domain/policy.py` plans a new mortgage for an amount, a prime share and a
term, as tracks in whole shekels that sum to the amount, each a Spitzer track of that term:

- A fixed unlinked track at the published average of such mortgage tracks.
- A prime track of the prime share of the amount, rounded down, at the entered average margin
  over prime ([Market data](market-data.md#the-entered-prime-margin)), or at prime itself while
  none is entered. A share of 0 leaves it out.
- A fixed track linked to the CPI at the published average of such tracks.

With a bank's offer (`PlanRates` in `domain/models.py`: a fixed unlinked rate, a margin over
prime from −1.5 to 20, and a CPI-linked rate), every track takes its offered rate in place of the
average, and the term search below runs at those rates.

The two fixed tracks share the rest evenly, the linked one taking the odd shekel. The prime share
runs from 0 to 66.66% (`MAX_PRIME_SHARE` in `domain/limits.py`): the Bank of Israel's directive
329 keeps the part of a housing loan at a variable rate to two thirds. A plan with a track under
1,000 ₪ is refused. At 901,001 ₪ and 33.33% the tracks are 300,349 ₪ fixed unlinked, 300,303 ₪
prime and 300,349 ₪ fixed linked.

With a payment ceiling in place of a term, `planned_term` gives the shortest term, in 6-month
steps up to 360, at which the tracks' first payments together stay within it, and 360 when
none does. A plan's ceiling is held against the first payment, where a loan's is held against
the highest: the ceiling is in today's shekels, and over a mortgage's years a linked track's
payment rises only with the CPI, which a person's income is expected to follow, so in today's
shekels the first payment is the plan's highest. The engine's `plan_mortgage` tool takes exactly
one of the two, and returns the tracks' first payments together, so a plan at 360 tells whether
it fits the ceiling: when the first payment is above it, the folder's conversation says so with
that payment (`ceiling_missed` of `application/mortgage_plan.py`).

A mortgage has one ceiling, its folder's, stored on the plan: the plan form's, or the one the
person stated in the folder's chat, which replaces it. No track holds a ceiling. A change of
tracks' terms in the folder's chat (`set_track_terms`) is held against it the same way, by the
first payments of all the open tracks together after the change: it is saved when they are at or
below the ceiling, and also when they are above it and lower than before, since the change brings
the mortgage closer to the ceiling. A mortgage with no ceiling takes any change.

### Proposed term

The term card is a first calculation from a stated assumption, which the person tunes on the card; a
real offer is later compared at the check's term. The agent chooses the term the same way for every
purpose, from the engine's searches in 6-month steps up to 120 months:

- The card takes the shortest term at which both typical tracks fit the check's ceiling, stated
  or derived (`shortest_comfortable_term`), else 120 months.
- While the check has no ceiling, the card assumes a payment of 1,000 ₪ (`FIRST_PAYMENT_TARGET`
  in `backend/src/loan_agent/domain/models.py`) and searches it the same way, so typing 1,000 ₪
  as the ceiling confirms the term the card showed.

The first payment shown on the card is the higher of the two tracks' first payments at that term.
The card states which assumption it used, with its amount, and says so when even 120 months does
not keep the payment under it.

### Comparing terms

Once a check has a recommendation, the person may ask for a shorter or a longer term without
naming one, in their own words or with the "קיצור תקופה" and "הארכת תקופה" chips. The agent then
prices the recommended option at its own term and at the next two whole multiples of 6 months in
that direction (72 gives 66 and 60, or 78 and 84; 70 gives 66 and 60), and the terms card shows
each with its payment today and its worst-case payment, marked when that passes the ceiling. A
marked term stays a choice: the mark informs, and the person decides. Every row is priced on the
recommended option itself, so its figures match the recommendation's. The rows stop at 6 months,
at the longest term the option's lender allows, and, going shorter, before the first term whose
payment at today's rates passes the ceiling by more than 1% of it. A term within that near miss
stays, its payment today marked, since a ceiling the person names is a round figure: 1,805 ₪
against a ceiling of 1,800 ₪ is theirs to judge. The same near miss lets a recommendation suggest
the nearest shorter term when none fits (see
[the recommendation](architecture/agent.md#the-recommendation)). That term's card says that
confirming it raises the ceiling to its payment, rounded up to the shekel, and its confirmation
saves both, so the recommendation made again fits the ceiling the person accepted. An offer whose
lender fixed its term has no other term to price. A chosen row is saved like a confirmed term
card, the open offers are priced at it, and the recommendation is made again. A row whose payment
today is a near miss saves that payment, rounded up to the shekel, as the ceiling too, and the
note under the table says so.

A term at or below an offer's grace period is never priced, since the period is part of the term.

A balloon on the whole loan has a terms card of its own. Its first monthly payment is the same at
every term, so the payment says nothing about which term to choose: a shorter one costs less
interest and brings the repayment of the whole loan closer. The card therefore has one row per whole
year, from 12 months to the longest term the lender allows (the check's longest when the lender
named none), in either direction asked, with a row for the current term when it falls between years.
Each row states the interest paid over the term, which is the total paid minus the loan amount and
the fees, and the sum due at its end, which grows with the term on a linked track. No row is left
out for the ceiling, and no term is preferred. For the same reason the recommendation never suggests
a shorter term for such an offer, nor names one as a remedy above the ceiling, nor ends its turn
with a card of longer ones.

### Remedies above the ceiling

When the recommended options do not fit the ceiling and no saved option for the term does, the
recommendation stands above the ceiling. An option that fits, whose worst historical window alone
passes the ceiling, is within it: its own chip on the card shows the worst payment, and no remedy is
offered. When the person's own change to the loan amount or term of a recommendation put it above
the ceiling, the turn also ends with the ceiling question, its box filled with the new highest
payment rounded up to the shekel, once per change. A check with real offers is measured by its
offers alone: the remedy is the shortest term, within what each lender allows, at which an offer
that leaves its term open fits (`shortest_comfortable_offer_term`), else asking the lenders for a
longer term or borrowing less. A balloon on the whole loan is left out of that search, since a
longer term never lowers its payment and a shorter one repays the whole loan sooner; when every
offer is such a balloon, the remedy is borrowing less. When the recommended offer itself fits at one
of the two longer terms the terms card prices, the turn ends with that card (see
[comparing terms](#comparing-terms)), put up by code, so the person always has a next step on the
screen; the agent's reply then offers no term. A recommended option repaid by equal principal has a
payment that falls every month, so it passes the ceiling only in its first months: the reply also
gives its first and last payments and the month from which every payment is within the ceiling, and
says the person may instead raise the ceiling to its highest payment, rounded up to the shekel. A
check with examples only gets two searches that give the person something concrete:

- The shortest term up to 120 months at which at least one typical track fits
  (`shortest_comfortable_term` with `any_track`).
- When no term fits, the largest loan (`largest_comfortable_loan`), in whole 1,000 ₪ up to the
  largest principal, on which at least one typical track fits at the confirmed term, or at 120
  months while the person has confirmed none; none when even 10,000 ₪ does not. A typical track
  has no fees, so its payment grows in proportion to the principal: the search scales the
  payment at 10,000 ₪ to the ceiling, then steps down by 1,000 ₪ until a track fits, which
  absorbs the rounding of payments.

### Offers with an open term

An offer that leaves the term open ("up to 84 months") goes through the same searches with its own
rate: 6-month steps below its maximum, then the maximum itself. Without a ceiling it is the first
term whose first payment is under 1,000 ₪ (`propose_offer_term`); with one, the first that fits it
(`shortest_comfortable_offer_term`); in either case the maximum when none does. An offer with a
grace period is searched only at terms longer than it, and the 1,000 ₪ is held against its first
payment past that period. A longer term only adds interest, so the offer is kept at that term. Each
track of an offer is searched on its own, and all of them are saved at the longest term found, since
the options of a check are compared at one term. A balloon on the whole loan is not searched, since
a longer term does not lower its payment: it follows the term of the tracks beside it, and an offer
of such balloons alone takes the longest term its lender allows. The term becomes the check's
confirmed term, which a later offer follows whatever its tracks. `save_offer` decides the term
itself, and refuses a call that also names another term. Before a term is confirmed, the person may
choose a term below the longest one, and the offer is then saved as one of that fixed term. The
offer form saves through it, so an offer gets the same term typed in words or entered in the form.

### A rolling check

A rolling check finances one purchase, such as a car, with two loans of the same months, which may
come from two lenders ([ADR 0022](adr/0022-a-rolling-check-is-one-check-of-two-parts.md)). Its
plan (`RollingPlan` in `backend/src/loan_agent/domain/models.py`) derives them, its two parts, from
four figures the person gives: the price, the own capital, the years and the expected sale price.

- The regular part is the price less the sale price: it repays the value the purchase loses.
- The balloon part is the sale price less the own capital: interest alone is paid each month, and
  the sale repays the whole of it, which leaves the person the own capital they started with.

A car of 150,000 ₪ with 50,000 ₪ of own capital, sold for 90,000 ₪ after 4 years, is a regular loan
of 60,000 ₪ and a balloon of 40,000 ₪, each for 48 months.

The years are whole, 1 to 7. Each part is 10,000 to 10,000,000 ₪, the engine's limits for a consumer
loan, so the two borrow at least 20,000 ₪ together. A plan outside these limits is refused, naming
the figure at fault: the own capital when it leaves under 20,000 ₪ to borrow, the sale price when
it leaves a part under 10,000 ₪ or the balloon above the maximum, the price when it makes the
regular part too large. An own capital of 0 is refused too, at the opening and at a change of the
plan in the chat: with none, the sale would leave the person nothing to roll on. Only the person
gives or changes a figure: when the plan is built in the chat, the assistant helps with the sale
price by asking what a similar car sells for today and names no price of its own. The one amount it
states is that of a regular loan it offers in place of a plan that does not fit, the car's price
less the own capital, and the chat opens that loan only once the person agrees to that amount or
gives another. The assistant refuses a wish to end with less than the own capital, as its
instructions say, and names what can be changed instead.

**Offers.** An offer is for one part, told by its repayment method: a balloon is for the balloon
part, any other method for the regular one. When the person's words do not tell, the model asks. An
offer typed with a monthly payment, or with its type open, is read for its part as a loan's offer is
([Reading an offer](#reading-an-offer)), a balloon as paying the interest alone each month: it is
saved once the person confirms a reading on its card, or at once when its rate and payment fit one
reading alone. A balloon on part of the loan is refused, and one told by a single sum, of the loan
or of its end, is a balloon on a loan of that sum. An offer is priced at its part's amount for the
plan's months, also when its lender quoted more. An offer for less than the part's amount, or whose
lender's longest term is below the plan's months, waits on its lender's answer, out of the
comparison, as an offer that does not cover a loan's check does ([Reading an
offer](#reading-an-offer)).

**Examples.** Each part has one example, a fixed unlinked loan at the published average rate, the
balloon part's repaid whole at the end. Both are saved with the plan. A part's example leaves with
the part's first real offer, saved or waiting, and is priced again when the recommendation needs a
payment for a part with no offer in the comparison. A part emptied of offers, with none waiting
either, also gets its example again when no recommendation is due: before the model's next call in
the turn, or at the turn's end.

**The pair rule.** Code recommends a pair, one offer of each part (`recommend` in
`backend/src/loan_agent/application/rolling_tools.py`), once either part has a real offer. The
example of a part with none lends its payment and total to the pair and is never preferred.

- Without a ceiling, the pair cheapest in total.
- With one, the cheapest in total of the pairs whose two highest recurring payments in today's
  calculation, summed, are at or below it. The ceiling is on the sum and decides no term. The sum
  and the ceiling are compared in whole shekels, as an option's payment is
  ([Fits the ceiling](#fits-the-ceiling), `within_ceiling_together`).
- When no pair fits, the pair with the lowest payments together. The gap is stated, with what the
  person may change and no figure suggested: 60,000 ₪ at a fixed 5% and a balloon of 40,000 ₪ at a
  fixed 6% pay 1,382 and 200 ₪ over 48 months, 82 ₪ above a ceiling of 1,500 ₪.
- A part's alternative is the cheapest in total of its other offers, whether or not it fits.
- An offer the person picks stays preferred for its part while a pair that contains their picks
  fits the ceiling. Picking an offer moves the other part to its cheapest offer that fits beside
  it when the one picked there does not; an offer that fits beside none is refused.

**A changed plan** applies to each part whose amount or months it changes, all of it or nothing:

- A real offer is priced again at the new amount and months, at its own rate. Its lender quoted
  other figures, so the reply says that each lender should confirm.
- An offer whose lender stated a longest term below the new months leaves the comparison and waits
  on its lender's answer. It carries what the lender quoted: the longest term as stated, and the
  amount quoted even when an earlier change priced the offer at another one. A yes adds the amount
  and months asked for to what the lender lends.
- An offer whose grace period reaches the new months leaves the check, waiting or saved.
- Any other waiting offer keeps its quote, measured against the changed plan.
- The part's example is priced again when no offer of it is left in the comparison.

A changed plan also drops the person's picks.

### A taken loan

A person who took one of a check's offers reports it, and the check then holds that loan in place of
the comparison ([agent](architecture/agent.md#the-recommendation)). The loan is the offer's track
with any term its lender approved otherwise (the rate, the margin over prime, the months), priced by
the engine as an offer is; the offer itself stays as quoted. The day the person gives for the
loan is the day of its first monthly payment, then one falls due on that day of every month, up to
the loan's term. When the person also gives the day the money was received, which comes before
it, the confirmation prices the loan again with its first period counted in the days between the
two ([A first period counted in days](#a-first-period-counted-in-days)), so the first payment is
the lender's; the later months are a twelfth of the annual rate each, where a lender that counts
every month's days charges a little more or less

(`payments_made` of `domain/models.py`, and `check/taken.ts` on the page, which counts to the
device's day). The months left are the term less the payments due, and the balance is the one the
priced schedule leaves after that many payments, the whole principal before the first. For a track
at prime or linked to the index the schedule assumes today's rate and index for the whole term, so
the page labels that balance "בתנאי היום". The day may be ahead, for a loan signed before it starts:
until its first payment the whole term and the whole principal are left.

What is paid by a day, today or one ahead, is split from the same schedule, counting the payments
due by that day (`taken_paid` of `application/check_tools.py`). The principal paid is the loan
amount less the balance. The interest paid is the sum of the interest column over the payments due,
as the schedule table computes that column, so a linked track's indexation is in it. The interest
ahead is the loan's whole interest (its total less the principal and the fees) less the interest
paid. For a loan approved on terms other than the offer's, the engine simulates those terms again,
and the split is refused when the simulation's balances are not the stored ones, which happens
once prime or the index assumption has moved.

A person may ask what the loan would cost if prime moved (`if_prime_moves`). The same question
about an option not taken, an offer or an example of one track, is priced the same way, with the
first payment taken as falling a month from today, on the same day of the month or the month's
last day, which the answer states; its figures on today's terms are the option's saved ones. Each
move is a calendar month and a number of points, and it takes effect with the loan's payment that
falls in that month, or with the first payment for a month before the loan starts. A month before
today's, one whose payment already fell due and one past the loan's last payment are refused, as is
a loan at a fixed rate. The engine prices the loan on the moves as steps (above), and the answer sets the
payment from each move's month, the loan's whole interest and its total paid beside the figures on
today's terms, and the balance on a day beside the balance of the stored schedule; each payment
comes with the annual rate the loan charges from that month. It is refused when the rate the engine
starts from is not the first month's rate of the loan's schedule, which happens once prime has moved
since the report or since the option was saved, and for an option of several tracks.

A person may name a sum they can repay early (`if_repaid_early`). The sum comes off the balance
left after the payments that fell due by today, and the payments still ahead are priced on today's
rates three ways (`repay_early` of `domain/history.py`, the engine's `simulate_early_repayment`):
as they are; over the same months, which lowers the monthly payment; and over the fewest months
whose payment is no higher than the unchanged one, found month by month, which shortens the loan.
Each comes with the interest still ahead, which for a linked track holds the CPI's rise, and the
answer sets the interest each of the two saves beside it. No figure includes a fee the lender
charges for an early repayment, which the answer states. While the check holds no confirmed taken
loan, the same question is priced on its one offer, or on the option the model names, with the sum
repaid before the first payment, which is a loan smaller by the sum; the answer states that, and
ends by saying that once the loan is reported as taken the question is answered from its balance
and dates. With several offers and no option named, the model is told to ask which. A loan of
several tracks, a balloon track, a loan whose payments all fell due and a sum that leaves no
balance are refused, as is a rate that moved since the report or since the option was saved.

While the report stands, the check's loan, term and offers do not change: every tool that would
change them refuses, and code recommends no more.

### Reading an offer

Lenders often word an offer so that one sentence fits several loans: "פריים 6.45" may mean prime +
6.45% or 6.45% in total, and "969 ₪ קבוע" names no rate at all. The agent's model extracts only what
the person said (the lender, the amount and term the lender quoted, a stated number, the monthly
payment and the type words פריים, קבוע and צמוד); the engine's `offer_readings`
(`domain/readings.py`) prices each loan those figures may mean, and the agent's
`application/offer_reading.py` decides between them. Every reading is one track with no fee, priced
on the amount and term the lender quoted, since the payment belongs to them, and its first payment
is the one of the base path. The track is one of equal payments (spitzer), and for the balloon of a
rolling check a balloon on the whole loan, whose months pay the interest alone. A reading whose rate
falls outside what the engine prices (a prime spread of -1.5 to 20, a fixed rate of 0% to 30%) is
left out.

The candidate readings:

- **With a stated number X**: prime + X; X as the total rate today, that is prime + (X - prime),
  only when the words say פריים; fixed X, not linked; and fixed X, linked to the CPI.
- **With a payment and no number**: first the rate r at which a fixed, unlinked track of the
  quoted amount and term starts with that payment; then fixed r, not linked; prime + (r - prime
  today); and fixed r, linked to the CPI. The linked reading is marked approximate: its base path
  indexes the balance by 2% a year before the first payment, so it starts a little above the
  quoted payment at the same rate.

The rate r is found by bisection between 0% and 30%: 40 halvings of the bracket, each keeping the
half whose first payment holds the quoted payment, leave it far narrower than 0.0001%. A payment
below the 0% payment or above the 30% one gives no rate and no reading. The upper bound is rounded
half up to 0.01%, 0.001% or 0.0001%, the first whose payment is the quoted one in whole shekels, so
a payment quoted in whole shekels shows back as quoted on a loan of any priced size: 969 ₪ on
45,000 ₪ over 60 months is 10.58%, and 18,500 ₪ on 1,000,000 ₪ over 60 months is 4.185%, since 4.18%
pays 18,497.86 ₪. When agorot in the quote leave no step whose payment is, 0.0001% stands, under
half a shekel away. On a balloon the payment is the principal times r / 12, so 200 ₪ on 40,000 ₪
is 6%. There 0.01% always gives back a quote in whole shekels on a loan up to 120,000 ₪, and
1,041 ₪ on 250,000 ₪ is 4.997%, since 5% pays 1,041.67 ₪, shown as 1,042 ₪. Every figure of a
reading (its total paid, its interest, its comparison with the market) is priced at that same
rate.

The decision, for an offer that states a number and quotes a payment: a reading fits when its
first payment is within 1% of the quoted payment, the edge included.

- **Exactly one fits**: the offer is identified and saved as a real offer, whatever its type words
  said, since the payment is the lender's own arithmetic. It is saved on the check's loan amount at
  the check's term, when its quote covers both (below).
- **Several fit**: the person sees those readings on a card and the offer awaits its lender.
- **None fits**: the type is not recognized and nothing is saved.

The analyzer compares single loans of the check's amount over the check's term, and never combines
lenders or tracks: payments over different terms do not compare, since a longer term always pays
less a month and more in total. A quote covers the check when its amount is the loan amount or more
and its term reaches the check's: a fixed term covers only itself, and an open one ("up to 60
months") every term up to its longest. An offer whose quote does not cover the check is never saved
by its reading, identified or not: it awaits its lender's answer on lending the loan amount for the
check's term on the same terms, and the card asks for whichever of the two the quote lacks. A yes
saves its reading, the identified one or the one chosen on the card, on the check's loan amount at
the check's term, as an offer whose lender allows terms up to the longer of the two; a no removes
the offer, which stays out of the comparison. An offer that covers the check is saved on the check's
amount and term as above. A check with no term yet takes an offer at its own, and the first real
offer saved makes that term the check's confirmed one, so the next offer is compared at it. An offer
that leaves its term open, as every offer from the form does, takes the term its search gives
([Offers with an open term](#offers-with-an-open-term)).

The same holds when the check's loan amount changes. A recommendation and every option belong to the
amount they were made for, so a new amount withdraws the recommendation of another amount and
removes every option of another amount. The examples go, and are saved anew for the new amount when
the person asks for them again. A real offer of a smaller amount than the new one awaits its
lender's answer on the new amount, with the reading it was saved by as its one reading. A real offer
of a larger amount is saved again on the new amount at the same terms. A balloon equal to the
principal follows the loan amount, in an offer saved again and in one saved by its lender's yes; a
balloon on part of the loan keeps its sum. The tracks of one lender's offer await one answer: the
lender answers for its whole offer, so a yes or a no on one of them settles every awaiting track of
the same lender, quoted amount and quoted term whose reading is known, and the page shows them on
one card. An offer keeps one id through all of this, awaiting or saved, so the id the agent learned
for it stays valid. A recommendation is made for a term too, so a new term withdraws it. An offer
whose lender allows the new term is priced again at it; any other offer (a fixed term, a longest
term below the new one) leaves the options and awaits its lender's answer on the new term, as an
offer of a smaller amount does; and an example of another term is not recommended. An offer whose
grace period is at least the new term, saved or awaiting its lender, leaves the check: no month
would repay the loan, so there is no question to ask its lender. A longer term does not bring it
back; the person enters it again.

An offer with only a number or only a payment goes to the card with every reading: a number alone
has no payment to fit against, and readings priced from a payment all match it. A payment that no
rate gives leaves no reading, and the type is not recognized. On a card, פריים keeps only the prime
readings when it has some; צמוד marks the linked fixed reading as the likely one, else קבוע the
unlinked one. An offer on a card is left out of the recommendation until the person confirms one of
its readings, which is then saved as the offer.

With prime at 4.75% (a Bank of Israel rate of 3.25% plus the 1.5 margin):

- **Leumi**, 45,000 ₪ over 60 months, "פריים פלוס 6 ... 972 שח קבוע": prime + 6% starts at
  972.81 ₪; 6% in total and fixed 6% both start at 869.98 ₪, and fixed 6% linked at 871.41 ₪.
  Only the first is within 9.72 ₪ of 972 ₪, so the offer is prime + 6%, 10.75% today, though the
  words said קבוע.
- **Max**, 20,000 ₪ over 24 months, "6.45 פריים, 934 ₪": prime + 6.45% starts at 934.01 ₪, and
  6.45% in total, the same as fixed 6.45%, at 890.47 ₪. The offer is prime + 6.45%, 11.2% today.
  On a check of 20,000 ₪ over 24 months it is saved. On a check of 45,000 ₪ over 54 months it
  waits for Max's answer on lending 45,000 ₪ for 54 months on the same terms; saved on 45,000 ₪
  at 24 months it would start near 2,100 ₪, a payment Max never quoted, beside offers that run
  for 54.
- **Avis**, 45,000 ₪ over 60 months, "969 ₪, קבוע", no rate: the payment amounts to a fixed
  10.58%, so the card shows fixed 10.58% not linked, prime + 5.83%, and about 10.58% linked, with
  the unlinked fixed reading likely because of קבוע.
