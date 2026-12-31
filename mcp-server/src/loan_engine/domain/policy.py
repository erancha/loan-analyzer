"""Typical tracks and the terms and loan sizes at which they fit a payment ceiling.

- lender_tracks(): fixed and prime tracks, both unlinked, priced from the published average bank
  rate: what most consumer lenders offer; for a mortgage, one fixed unlinked track at the
  published average of such mortgage tracks
- suggest_tracks(): the lender tracks and a fixed track linked to the CPI: a pension fund's, or
  for a mortgage one at the published average of such mortgage tracks
- shortest_comfortable_term(): the shortest term at which the lender tracks fit the ceiling
- shortest_comfortable_offer_term(): the same search for one real offer, up to its longest term
- proposed_term(), proposed_offer_term(): the shortest term whose first payment, past any grace
  period, is under a limit
- planned_tracks(): a mortgage planned for an amount: a prime track at a share of it, and two
  fixed tracks, unlinked and linked to the CPI, at the published averages
- planned_term(): the shortest term at which a planned mortgage's first payment fits a ceiling
- largest_comfortable_loan(): the largest loan on which a track fits the ceiling at a given term
- market_average(): the published average rate a track's rate is shown beside
- rate_against_market(): whether a track's rate today is above, similar to or below that average
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from typing import Literal

from loan_engine.domain.assumptions import (
    LOAN_STEP,
    PENSION_FUND_RATE,
    SIMILAR_RATE_POINTS,
    TERM_STEP,
)
from loan_engine.domain.history import MarketHistory, rate_today, simulate
from loan_engine.domain.limits import MAX_PRINCIPAL, MIN_MORTGAGE_PRINCIPAL, MIN_PRINCIPAL
from loan_engine.domain.models import PlanRates, Track, max_term


def _terms(mortgage: bool) -> range:
    return range(TERM_STEP, max_term(mortgage) + 1, TERM_STEP)


RateAgainstMarket = Literal["above", "similar", "below"]


@dataclass(frozen=True)
class MarketAverage:
    """A published average annual percent on new loans, with its month."""

    rate: Decimal
    month: date


def lender_tracks(
    principal: Decimal, term_months: int, history: MarketHistory, *, mortgage: bool = False
) -> list[Track]:
    """Unlinked tracks only: no published series covers CPI-linked consumer loans. A mortgage
    gets the fixed track alone, since no fetched series prices a mortgage's prime track."""
    common = {
        "principal": principal,
        "term_months": term_months,
        "cpi_linked": False,
        "method": "spitzer",
        "mortgage": mortgage,
    }
    if mortgage:
        return [Track(rate_kind="fixed", annual_rate=history.mortgage_fixed_rate, **common)]  # type: ignore[arg-type]
    return [
        Track(rate_kind="fixed", annual_rate=history.consumer_rate, **common),  # type: ignore[arg-type]
        Track(
            rate_kind="prime",
            prime_spread=history.consumer_rate - history.consumer_month_prime,
            **common,  # type: ignore[arg-type]
        ),
    ]


def suggest_tracks(
    principal: Decimal, term_months: int, history: MarketHistory, *, mortgage: bool = False
) -> list[Track]:
    """The lender tracks, then a fixed track linked to the CPI: a pension fund's loan to its
    member, or for a mortgage a track at the published average of such mortgage tracks."""
    linked = Track(
        principal=principal,
        term_months=term_months,
        rate_kind="fixed",
        annual_rate=history.mortgage_linked_rate if mortgage else PENSION_FUND_RATE,
        cpi_linked=True,
        method="spitzer",
        mortgage=mortgage,
    )
    return [*lender_tracks(principal, term_months, history, mortgage=mortgage), linked]


def market_average(track: Track, history: MarketHistory) -> MarketAverage | None:
    """The average on consumer loans for a consumer loan's track, and for a mortgage's fixed
    track the average of mortgage tracks linked as it is. A mortgage's unlinked prime track is
    set against today's prime plus the entered average margin on such tracks, with the margin's
    month. A mortgage's linked track whose rate changes is set against the average of such
    tracks. None for a prime track while no margin is entered, for a mortgage's linked prime
    track, which the entered margin does not describe, for an unlinked track whose rate changes,
    which no published average describes, and for a linked one while the history holds no
    average of its kind."""
    if not track.mortgage:
        return MarketAverage(history.consumer_rate, history.consumer_rate_month)
    if track.rate_changes_after_months is not None:
        if not track.cpi_linked or history.mortgage_linked_changing_rate is None:
            return None
        return MarketAverage(history.mortgage_linked_changing_rate, history.mortgage_rate_month)
    if track.rate_kind == "prime":
        if track.cpi_linked or history.mortgage_prime_margin is None:
            return None
        assert history.mortgage_prime_margin_month is not None, "a margin has its month"
        assert track.prime_spread is not None, "a prime track has its spread"
        prime = rate_today(track, history) - track.prime_spread
        return MarketAverage(
            prime + history.mortgage_prime_margin, history.mortgage_prime_margin_month
        )
    rate = history.mortgage_linked_rate if track.cpi_linked else history.mortgage_fixed_rate
    return MarketAverage(rate, history.mortgage_rate_month)


def rate_against_market(track: Track, history: MarketHistory) -> RateAgainstMarket | None:
    """None for a track with no average, and for a consumer loan's CPI-linked track: its rate is
    on top of the CPI, so setting it against the unlinked consumer average would compare unlike
    rates. A mortgage's linked track is set against the average of linked tracks."""
    average = market_average(track, history)
    if average is None or (track.cpi_linked and not track.mortgage):
        return None
    gap = rate_today(track, history) - average.rate
    if abs(gap) <= SIMILAR_RATE_POINTS:
        return "similar"
    return "above" if gap > 0 else "below"


def shortest_comfortable_term(
    principal: Decimal,
    payment_ceiling: Decimal,
    history: MarketHistory,
    *,
    any_track: bool = False,
    mortgage: bool = False,
) -> int | None:
    """The shortest term, in TERM_STEP-month steps up to max_term(mortgage), at which every lender
    track's highest recurring payment in today's calculation stays within the payment ceiling, or
    with any_track at least one track's does; None when no term does."""
    return _first_term(
        _terms(mortgage),
        lambda term: lender_tracks(principal, term, history, mortgage=mortgage),
        _within_ceiling(payment_ceiling, history, any_track=any_track),
    )


def shortest_comfortable_offer_term(
    offer: Track, payment_ceiling: Decimal, history: MarketHistory
) -> int | None:
    """The same search for a real offer whose term_months is the longest it allows: TERM_STEP-month
    steps below that term, then that term itself, all longer than its grace period; None when no
    term fits."""
    return _first_term(
        _offer_terms(offer),
        _offer_at(offer),
        _within_ceiling(payment_ceiling, history, any_track=False),
    )


def proposed_term(
    principal: Decimal, payment_limit: Decimal, history: MarketHistory, *, mortgage: bool = False
) -> int:
    """The shortest term, in TERM_STEP-month steps up to max_term(mortgage), at which every
    lender track's first payment is below the limit; that longest term when none is."""
    term = _first_term(
        _terms(mortgage),
        lambda term: lender_tracks(principal, term, history, mortgage=mortgage),
        _first_payments_below(payment_limit, history),
    )
    return max_term(mortgage) if term is None else term


def proposed_offer_term(offer: Track, payment_limit: Decimal, history: MarketHistory) -> int:
    """The same over the terms shortest_comfortable_offer_term tries, reading the first payment
    past any grace period; the offer's own term_months when none has it below the limit."""
    term = _first_term(
        _offer_terms(offer), _offer_at(offer), _first_payments_below(payment_limit, history)
    )
    return offer.term_months if term is None else term


def planned_tracks(
    principal: Decimal,
    prime_share: Decimal,
    term_months: int,
    history: MarketHistory,
    rates: PlanRates | None = None,
) -> list[Track]:
    """A mortgage of principal over term_months as three tracks, in whole shekels that sum to
    it: a fixed unlinked track, a prime track at prime_share percent of the amount, and a fixed
    track linked to the CPI, the two fixed tracks sharing the rest evenly. A fixed track takes
    the published average of its kind, and the prime track the entered average margin, or prime
    itself while none is entered; rates, a bank's offer, replace all three. A share of 0 leaves
    the two fixed tracks. Raises ValueError for a track under MIN_MORTGAGE_PRINCIPAL."""
    prime_amount = (principal * prime_share / 100).to_integral_value(ROUND_DOWN)
    fixed_amount = ((principal - prime_amount) / 2).to_integral_value(ROUND_DOWN)
    linked_amount = principal - prime_amount - fixed_amount
    if rates is None:
        margin = history.mortgage_prime_margin
        fixed_rate, linked_rate = history.mortgage_fixed_rate, history.mortgage_linked_rate
    else:
        margin, fixed_rate, linked_rate = rates.prime_margin, rates.fixed_rate, rates.linked_rate
    planned: list[tuple[str, Decimal, dict[str, object]]] = [
        (
            "fixed unlinked",
            fixed_amount,
            {"rate_kind": "fixed", "annual_rate": fixed_rate},
        ),
        (
            "prime",
            prime_amount,
            {"rate_kind": "prime", "prime_spread": Decimal(0) if margin is None else margin},
        ),
        (
            "fixed linked",
            linked_amount,
            {
                "rate_kind": "fixed",
                "annual_rate": linked_rate,
                "cpi_linked": True,
            },
        ),
    ]
    tracks = []
    for name, amount, rate in planned:
        if name == "prime" and amount == 0:
            continue
        if amount < MIN_MORTGAGE_PRINCIPAL:
            raise ValueError(
                f"the plan's {name} track of {amount:,} ₪ is under the smallest mortgage track, "
                f"{MIN_MORTGAGE_PRINCIPAL:,} ₪"
            )
        fields = {"cpi_linked": False, **rate}
        tracks.append(
            Track(
                principal=amount,
                term_months=term_months,
                method="spitzer",
                mortgage=True,
                **fields,  # type: ignore[arg-type]
            )
        )
    return tracks


def planned_term(
    principal: Decimal,
    prime_share: Decimal,
    payment_ceiling: Decimal,
    history: MarketHistory,
    rates: PlanRates | None = None,
) -> int:
    """The shortest term, in TERM_STEP-month steps up to a mortgage's longest, at which the
    first payments of planned_tracks at rates together stay within the payment ceiling; that
    longest term when none does. The ceiling is in today's shekels, and so is the first payment:
    a linked track's later payments rise only with the CPI."""
    term = _first_term(
        _terms(True),
        lambda term: planned_tracks(principal, prime_share, term, history, rates),
        lambda tracks: planned_first_payment(tracks, history) <= payment_ceiling,
    )
    return max_term(True) if term is None else term


def planned_first_payment(tracks: list[Track], history: MarketHistory) -> Decimal:
    """The first payments of a planned mortgage's tracks together, ₪."""
    return sum((simulate(track, history).base.first_payment for track in tracks), Decimal(0))


def largest_comfortable_loan(
    payment_ceiling: Decimal, term_months: int, history: MarketHistory, *, mortgage: bool = False
) -> Decimal | None:
    """The largest loan, in whole LOAN_STEP shekels up to MAX_PRINCIPAL, for which at least one
    lender track over term_months stays within the payment ceiling; None when even
    MIN_PRINCIPAL does not."""

    def best_peak(principal: Decimal) -> Decimal:
        tracks = lender_tracks(principal, term_months, history, mortgage=mortgage)
        return min(_peak_payments(tracks, history))

    # A lender track carries no fee, so its payment grows in proportion to the principal and
    # the peak at MIN_PRINCIPAL places the answer; the loop absorbs the rounding of payments. It
    # starts a step above, since a payment that passes the ceiling by less than half a shekel fits.
    proportional = MIN_PRINCIPAL * payment_ceiling / best_peak(Decimal(MIN_PRINCIPAL))
    loan = min((proportional // LOAN_STEP + 1) * LOAN_STEP, Decimal(MAX_PRINCIPAL))
    while loan >= MIN_PRINCIPAL and not _fits(best_peak(loan), payment_ceiling):
        loan -= LOAN_STEP
    return loan if loan >= MIN_PRINCIPAL else None


def _peak_payments(tracks: list[Track], history: MarketHistory) -> list[Decimal]:
    """Each track's highest recurring payment in today's calculation: at today's rates, with
    the inflation that calculation assumes for a linked track. The worst historical window
    informs the person and decides nothing, so no search reads it."""
    return [simulate(track, history).base.max_payment for track in tracks]


def _offer_terms(offer: Track) -> list[int]:
    # _offer_at copies without validation, so a term within the grace period is left out here.
    terms = [*range(TERM_STEP, offer.term_months, TERM_STEP), offer.term_months]
    return [term for term in terms if term > offer.grace_months]


def _offer_at(offer: Track) -> Callable[[int], list[Track]]:
    return lambda term: [offer.model_copy(update={"term_months": term})]


def _within_ceiling(
    payment_ceiling: Decimal, history: MarketHistory, *, any_track: bool
) -> Callable[[list[Track]], bool]:
    decisive = min if any_track else max
    return lambda tracks: _fits(decisive(_peak_payments(tracks, history)), payment_ceiling)


def _fits(payment: Decimal, payment_ceiling: Decimal) -> bool:
    """Whether a payment fits a ceiling. Both are compared in whole shekels, as a person reads
    them, so a payment is never above a ceiling stated as the same figure."""
    whole = Decimal(1)
    return payment.quantize(whole, ROUND_HALF_UP) <= payment_ceiling.quantize(whole, ROUND_HALF_UP)


def _first_payments_below(
    payment_limit: Decimal, history: MarketHistory
) -> Callable[[list[Track]], bool]:
    return lambda tracks: all(
        simulate(track, history).base.lasting_payment < payment_limit for track in tracks
    )


def _first_term(
    terms: Iterable[int],
    tracks_at: Callable[[int], list[Track]],
    accepts: Callable[[list[Track]], bool],
) -> int | None:
    """The first of the terms at which the tracks it gives are accepted; None when none is."""
    return next((term for term in terms if accepts(tracks_at(term))), None)
