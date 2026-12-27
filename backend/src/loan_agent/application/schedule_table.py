"""The month-by-month repayment schedule of one saved option, as the table the page shows, built
from the engine's rows of the simulation the option's total was saved with, with no engine call.

- schedule_table: a row per month (payment, interest, principal, balance), the fees and the
  totals, every amount a decimal string
- interest_total: what a track costs over its principal, its fees left out

A row's principal is how far the balance fell that month, and its interest is the rest of what
the engine split into interest and principal, so the principals sum to the loan exactly. For an
unlinked track that moves at most the agora the engine's separate rounding left between them. A
linked track's engine row holds the interest on the indexed balance and a principal that also
repays the indexation, so its indexation lands in the interest column, which then holds what the
loan costs over its principal.

The totals are the option's stored figures, not sums of the rows: the engine rounds each row and
the total separately, so the rows' payments can differ from the total by agorot, and the total
row must equal the figure the person clicked.
"""

from collections.abc import Mapping
from decimal import Decimal
from typing import Any, cast

from loan_agent.domain.models import Option


def schedule_table(option: Option, simulation: Mapping[str, Any]) -> dict[str, Any]:
    """The option's single track as table rows, from the engine's simulation of it. Raises
    ValueError when the simulation is not the one behind the option's total."""
    (track,) = cast(list[Mapping[str, object]], option.loan["tracks"])
    (priced,) = simulation["tracks"]
    if Decimal(simulation["total_paid"]) != option.summary.total_paid:
        raise ValueError(
            f"the simulation totals {simulation['total_paid']}, "
            f"option {option.id} {option.summary.total_paid}"
        )
    rows = []
    opening = option.principal
    for row in priced["schedule"]:
        balance = Decimal(row["balance"])
        principal = opening - balance
        interest = Decimal(row["interest"]) + Decimal(row["principal"]) - principal
        rows.append(
            {
                "month": row["month"],
                "payment": row["payment"],
                "interest": str(interest),
                "principal": str(principal),
                "balance": row["balance"],
            }
        )
        opening = balance
    if opening != 0:
        raise ValueError(f"option {option.id}'s schedule ends on a balance of {opening}")
    total = option.summary.total_paid
    return {
        "rows": rows,
        "one_time_fee": str(_fee(track, "one_time_fee")),
        "monthly_fee": str(_fee(track, "monthly_fee")),
        "totals": {
            "payment": str(total),
            "interest": str(interest_total(track, total, len(rows))),
            "principal": str(option.principal),
        },
    }


def interest_total(track: Mapping[str, object], total_paid: Decimal, term_months: int) -> Decimal:
    """What total_paid over term_months holds beyond the track's principal and its fees. For a
    linked track the CPI's rise is in it."""
    fees = _fee(track, "one_time_fee") + _fee(track, "monthly_fee") * term_months
    return total_paid - Decimal(str(track["principal"])) - fees


def _fee(track: Mapping[str, object], key: str) -> Decimal:
    """A saved track's fee: absent or None when the offer has none, else a string or number."""
    value = track.get(key)
    return Decimal(0) if value is None else Decimal(str(value))
