"""Persistence of the last good MarketHistory as one JSON file, replaced atomically.

- SeriesStore.save() / load(): the whole history
- SeriesStore.save_prime_margin(): the entered average margin on mortgage prime tracks, set in
  the stored file
"""

import json
import os
import tempfile
from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from loan_engine.domain.history import MarketHistory


class SeriesStore:
    """Holds one MarketHistory at path; a reader sees the old file or the new, never a mix."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def save(self, history: MarketHistory, fetched_at: datetime) -> None:
        document = {
            "fetched_at": fetched_at.isoformat(),
            "months": [d.isoformat() for d in history.months],
            "boi_rate": [str(v) for v in history.boi_rate],
            "monthly_inflation": [str(v) for v in history.monthly_inflation],
            "current_boi_rate": str(history.current_boi_rate),
            "rate_as_of": history.rate_as_of.isoformat(),
            "cpi_as_of": history.cpi_as_of.isoformat(),
            "consumer_rate": str(history.consumer_rate),
            "consumer_rate_month": history.consumer_rate_month.isoformat(),
            "consumer_month_prime": str(history.consumer_month_prime),
            "mortgage_fixed_rate": str(history.mortgage_fixed_rate),
            "mortgage_linked_rate": str(history.mortgage_linked_rate),
            "mortgage_rate_month": history.mortgage_rate_month.isoformat(),
            **_changing_rate(history),
        }
        if history.mortgage_prime_margin is not None:
            assert history.mortgage_prime_margin_month is not None, "a margin has its month"
            document |= _prime_margin(
                history.mortgage_prime_margin, history.mortgage_prime_margin_month
            )
        self._write(document)

    def save_prime_margin(self, margin: Decimal, month: date) -> None:
        """Sets the margin and its month in the stored history, which must exist."""
        document = json.loads(self._path.read_text(encoding="utf-8"))
        self._write(document | _prime_margin(margin, month))

    def _write(self, document: Mapping[str, object]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(dir=self._path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as temp:
                json.dump(document, temp)
            os.replace(temp_name, self._path)
        except BaseException:
            Path(temp_name).unlink(missing_ok=True)
            raise

    def load(self) -> MarketHistory | None:
        """The stored history, or None when nothing has been saved yet."""
        if not self._path.exists():
            return None
        document = json.loads(self._path.read_text(encoding="utf-8"))
        # Absent until a person enters the margin.
        margin = document.get("mortgage_prime_margin")
        # Absent from a history stored before the engine fetched it.
        changing = document.get("mortgage_linked_changing_rate")
        return MarketHistory(
            months=tuple(date.fromisoformat(d) for d in document["months"]),
            boi_rate=tuple(Decimal(v) for v in document["boi_rate"]),
            monthly_inflation=tuple(Decimal(v) for v in document["monthly_inflation"]),
            current_boi_rate=Decimal(document["current_boi_rate"]),
            rate_as_of=date.fromisoformat(document["rate_as_of"]),
            cpi_as_of=date.fromisoformat(document["cpi_as_of"]),
            consumer_rate=Decimal(document["consumer_rate"]),
            consumer_rate_month=date.fromisoformat(document["consumer_rate_month"]),
            consumer_month_prime=Decimal(document["consumer_month_prime"]),
            mortgage_fixed_rate=Decimal(document["mortgage_fixed_rate"]),
            mortgage_linked_rate=Decimal(document["mortgage_linked_rate"]),
            mortgage_rate_month=date.fromisoformat(document["mortgage_rate_month"]),
            mortgage_prime_margin=None if margin is None else Decimal(margin),
            mortgage_prime_margin_month=(
                None
                if margin is None
                else date.fromisoformat(document["mortgage_prime_margin_month"])
            ),
            mortgage_linked_changing_rate=None if changing is None else Decimal(changing),
        )


def _changing_rate(history: MarketHistory) -> dict[str, str]:
    if history.mortgage_linked_changing_rate is None:
        return {}
    return {"mortgage_linked_changing_rate": str(history.mortgage_linked_changing_rate)}


def _prime_margin(margin: Decimal, month: date) -> dict[str, str]:
    return {
        "mortgage_prime_margin": str(margin),
        "mortgage_prime_margin_month": month.isoformat(),
    }
