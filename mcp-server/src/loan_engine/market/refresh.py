"""Fetches the market series, builds a MarketHistory and keeps it, falling back to the stored one.

- build_history(): aligns the daily rate, the CPI and the average-rate series into a
  MarketHistory
- refresh(): fetches, saves on success with the entered prime margin of the stored history, and
  returns the stored history when a fetch or the alignment fails
"""

from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal

import httpx2
import structlog

from loan_engine.domain.assumptions import PRIME_MARGIN
from loan_engine.domain.history import MarketHistory
from loan_engine.market.boi import (
    CONSUMER_RATE_URL,
    MORTGAGE_FIXED_RATE_URL,
    MORTGAGE_LINKED_CHANGING_BASE_URL,
    MORTGAGE_LINKED_CHANGING_MARGIN_URL,
    MORTGAGE_LINKED_RATE_URL,
    boi_monthly,
    fetch_average_rate,
    fetch_boi,
)
from loan_engine.market.cbs import fetch_cpi
from loan_engine.market.store import SeriesStore

_log = structlog.get_logger()

_SERIES_START = date(1994, 1, 1)
_AVERAGE_RATE_LOOKBACK_MONTHS = 24

_Series = list[tuple[date, Decimal]]


class MarketDataUnavailableError(RuntimeError):
    pass


def build_history(
    daily_boi: _Series,
    cpi: _Series,
    consumer: _Series,
    mortgage_fixed: _Series,
    mortgage_linked: _Series,
    mortgage_linked_changing: tuple[_Series, _Series],
) -> MarketHistory:
    """Monthly points are the months in both the Bank of Israel monthly series and the CPI. The
    mortgage averages come from one publication, so their latest months must be the same.
    mortgage_linked_changing is the average base rate and the average margin of linked loans at
    a changing rate, whose sum is their average rate."""
    monthly_boi = dict(boi_monthly(daily_boi))
    inflation = dict(cpi)
    months = tuple(sorted(monthly_boi.keys() & inflation.keys()))
    if not months:
        raise ValueError(
            "Bank of Israel rate and CPI share no month: rate "
            f"{min(monthly_boi):%Y-%m}..{max(monthly_boi):%Y-%m}, "
            f"CPI {min(inflation):%Y-%m}..{max(inflation):%Y-%m}"
        )
    consumer_month, consumer_rate = consumer[-1]
    if consumer_month not in monthly_boi:
        raise ValueError(
            f"consumer rate month {consumer_month:%Y-%m} is outside the Bank of Israel rate "
            f"range {min(monthly_boi):%Y-%m}..{max(monthly_boi):%Y-%m}"
        )
    mortgage_month, mortgage_fixed_rate = mortgage_fixed[-1]
    linked_month, mortgage_linked_rate = mortgage_linked[-1]
    if linked_month != mortgage_month:
        raise ValueError(
            "the mortgage averages end in different months: fixed unlinked "
            f"{mortgage_month:%Y-%m}, fixed linked {linked_month:%Y-%m}"
        )
    changing_base, changing_margin = mortgage_linked_changing
    base_month, base_rate = changing_base[-1]
    margin_month, margin = changing_margin[-1]
    if not base_month == margin_month == mortgage_month:
        raise ValueError(
            "the mortgage averages end in different months: fixed unlinked "
            f"{mortgage_month:%Y-%m}, linked changing base {base_month:%Y-%m}, margin "
            f"{margin_month:%Y-%m}"
        )
    rate_as_of, current_boi_rate = daily_boi[-1]
    return MarketHistory(
        months=months,
        boi_rate=tuple(monthly_boi[m] for m in months),
        monthly_inflation=tuple(inflation[m] for m in months),
        current_boi_rate=current_boi_rate,
        rate_as_of=rate_as_of,
        cpi_as_of=cpi[-1][0],
        consumer_rate=consumer_rate,
        consumer_rate_month=consumer_month,
        consumer_month_prime=monthly_boi[consumer_month] + PRIME_MARGIN,
        mortgage_fixed_rate=mortgage_fixed_rate,
        mortgage_linked_rate=mortgage_linked_rate,
        mortgage_rate_month=mortgage_month,
        mortgage_linked_changing_rate=base_rate + margin,
    )


async def refresh(store: SeriesStore, client: httpx2.AsyncClient) -> MarketHistory:
    """Fetch and save fresh market data, or return the stored history if a series fails to fetch
    or the series fail to align.

    Raises MarketDataUnavailableError naming the failed series when nothing is stored.
    """
    today = date.today()
    averages_start = _months_back(today, _AVERAGE_RATE_LOOKBACK_MONTHS)
    failed: dict[str, Exception] = {}
    fetched: dict[str, _Series] = {}
    fetches: dict[str, Callable[[], Awaitable[_Series]]] = {
        "boi_rate": lambda: fetch_boi(client, _SERIES_START),
        "cpi": lambda: fetch_cpi(client, _SERIES_START),
        "consumer_rate": lambda: fetch_average_rate(client, CONSUMER_RATE_URL, averages_start),
        "mortgage_fixed_rate": lambda: fetch_average_rate(
            client, MORTGAGE_FIXED_RATE_URL, averages_start
        ),
        "mortgage_linked_rate": lambda: fetch_average_rate(
            client, MORTGAGE_LINKED_RATE_URL, averages_start
        ),
        "mortgage_linked_changing_base": lambda: fetch_average_rate(
            client, MORTGAGE_LINKED_CHANGING_BASE_URL, averages_start
        ),
        "mortgage_linked_changing_margin": lambda: fetch_average_rate(
            client, MORTGAGE_LINKED_CHANGING_MARGIN_URL, averages_start
        ),
    }
    for name, fetch in fetches.items():
        try:
            fetched[name] = await fetch()
        except (httpx2.HTTPError, ValueError, KeyError) as error:
            failed[name] = error

    history = None
    if not failed:
        try:
            history = build_history(
                fetched["boi_rate"],
                fetched["cpi"],
                fetched["consumer_rate"],
                fetched["mortgage_fixed_rate"],
                fetched["mortgage_linked_rate"],
                (
                    fetched["mortgage_linked_changing_base"],
                    fetched["mortgage_linked_changing_margin"],
                ),
            )
        except ValueError as error:
            failed["series_alignment"] = error
    stored = store.load()
    if history is not None:
        if stored is not None:
            # No fetched series holds the margin a person entered, so it lives only in the store.
            history = replace(
                history,
                mortgage_prime_margin=stored.mortgage_prime_margin,
                mortgage_prime_margin_month=stored.mortgage_prime_margin_month,
            )
        store.save(history, datetime.now(UTC))
        _log.info("market data refreshed", **_data_dates(history))
        return history

    names = sorted(failed)
    if stored is None:
        raise MarketDataUnavailableError(
            f"no stored market data and these series failed: {', '.join(names)}"
        ) from next(iter(failed.values()))
    _log.warning(
        "market data fetch failed; using stored data",
        failed_series=names,
        errors={name: repr(error) for name, error in failed.items()},
        **_data_dates(stored),
    )
    return stored


def _data_dates(history: MarketHistory) -> dict[str, str]:
    return {
        "rate_as_of": history.rate_as_of.isoformat(),
        "cpi_as_of": history.cpi_as_of.isoformat(),
        "consumer_rate_month": history.consumer_rate_month.isoformat(),
        "mortgage_rate_month": history.mortgage_rate_month.isoformat(),
    }


def _months_back(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 - months
    return date(index // 12, index % 12 + 1, 1)
