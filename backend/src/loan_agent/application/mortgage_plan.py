"""A mortgage the engine planned for an amount, as the figures a mortgage folder loads.

- PLAN_LENDER: the lender a planned mortgage's tracks name, since no bank offered them
- plan_figures(): the plan's tracks as the figures mortgage_text writes
- limit_missed(): what the person reads when no term brings the plan under their payment limit
"""

from decimal import ROUND_HALF_UP, Decimal

from loan_agent.application.mortgage_text import TrackFigures, shekels_text
from loan_agent.ports.engine import MortgagePlan

PLAN_LENDER = "תכנון"


def plan_figures(plan: MortgagePlan) -> list[TrackFigures]:
    return [
        TrackFigures(
            track.rate_kind, track.rate, track.cpi_linked, track.principal, plan.term_months
        )
        for track in plan.tracks
    ]


def limit_missed(plan: MortgagePlan, payment_limit: Decimal | None) -> str | None:
    """The line telling the person, after the plan's tracks are loaded, that its first payment is
    above payment_limit, which happens only at the longest term; None when no limit was given or
    the plan is within it."""
    if payment_limit is None or plan.first_payment <= payment_limit:
        return None
    payment = plan.first_payment.quantize(Decimal(1), ROUND_HALF_UP)
    return (
        f"לידיעתך, גם בתקופה הארוכה ביותר, {plan.term_months} חודשים, ההחזר החודשי הראשון "
        f"של המסלולים יחד הוא {shekels_text(payment)}, מעל להחזר המרבי שביקשת, "
        f"{shekels_text(payment_limit)}."
    )
