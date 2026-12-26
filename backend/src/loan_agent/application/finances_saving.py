"""Saves the person's finances, the two figures of the help path, and the payment ceiling the
engine derives from them for the check they were told in, once both are known. The model's
update_finances tool and the page's figures panel both save through save_finances, so the two
write the same rows and emit the same event.

- save_finances: merge, store, derive and store the check's ceiling, emit finances.updated with the
  engine's two caps behind a ceiling derived in this save, so the page can show the calculation
"""

from collections.abc import Mapping
from dataclasses import asdict
from typing import TYPE_CHECKING

from loan_agent.domain.errors import FolderHoldsNoLoanError
from loan_agent.domain.models import (
    BorrowingCheck,
    Check,
    Finances,
    LoanCheck,
    MortgageFolder,
    NewCheck,
    TrackCheck,
)
from loan_agent.ports.engine import Bounds
from loan_agent.ports.events import FINANCES_UPDATED

if TYPE_CHECKING:
    # check_tools saves through this module, so importing ToolDeps at run time would be circular.
    from loan_agent.application.check_tools import ToolDeps


async def save_finances(
    check_id: str, user_id: str, update: Mapping[str, object], deps: "ToolDeps"
) -> tuple[BorrowingCheck, Finances]:
    """Merges update into the person's finances and, once both figures are known, derives this
    check's ceiling from them; an empty update derives the ceiling from the figures as they stand.
    The person's other checks keep their ceilings. A track of a mortgage holds no ceiling either,
    since the mortgage's is its folder's, so its save keeps the figures alone. A mortgage folder
    raises FolderHoldsNoLoanError. Raises FinancesError, naming the field, or the engine's
    EngineError
    before anything is saved. A derived ceiling replaces whatever ceiling the check held, stated or
    derived: the source given last wins. The event carries the check's ceiling and its source
    after the save, and the caps the ceiling was derived from when this save derived it."""
    held = _borrowing(await deps.checks.get(user_id, check_id))
    finances = (await deps.finances.get(user_id)).merged(update)
    missing = finances.missing()
    bounds = None
    if not missing and not isinstance(held, TrackCheck):
        bounds = await deps.engine.assess(finances.engine_profile())
    await deps.finances.set(user_id, finances)
    if bounds is not None:
        await deps.checks.set_ceiling(check_id, bounds.payment_ceiling, "finances")
    saved = _borrowing(await deps.checks.get(user_id, check_id))
    await deps.sink.emit(
        check_id,
        FINANCES_UPDATED,
        {
            "finances": {
                name: None if value is None else str(value)
                for name, value in asdict(finances).items()
            },
            "missing": list(missing),
            "payment_ceiling": None
            if saved.payment_ceiling is None
            else str(saved.payment_ceiling),
            "ceiling_source": saved.ceiling_source,
            "ceiling_basis": None if bounds is None else _basis(bounds),
        },
    )
    return saved, finances


def _basis(bounds: Bounds) -> dict[str, str]:
    """The two caps, each with its share as a percent: the ceiling is the lower of them."""
    return {
        "income_percent": str(bounds.income_share * 100),
        "ceiling_by_income_share": str(bounds.ceiling_by_income_share),
        "disposable_percent": str(bounds.disposable_share * 100),
        "ceiling_by_disposable_income": str(bounds.ceiling_by_disposable_income),
    }


def _borrowing(check: Check) -> BorrowingCheck:
    if isinstance(check, MortgageFolder):
        raise FolderHoldsNoLoanError(check.id)
    assert isinstance(check, NewCheck | LoanCheck)
    return check
