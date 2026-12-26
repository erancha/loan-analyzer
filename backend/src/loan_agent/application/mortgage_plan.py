"""A mortgage the engine planned for an amount, as the figures a mortgage folder loads.

- PLAN_LENDER: the lender a mortgage planned at the market's averages names, since no bank
  offered it
- PlanOffer: a bank's offer a mortgage is planned from, its name and its rates
- offer_record(): the offer as the plan's mortgage.planned event holds it
- plan_figures(): the plan's tracks as the figures mortgage_text writes
- ceiling_missed(): what the person reads when no term fits the plan under their ceiling
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from loan_agent.application.mortgage_text import TrackFigures, shekels_text
from loan_agent.ports.engine import EnginePlan, PlanRates

PLAN_LENDER = "תכנון"


@dataclass(frozen=True)
class PlanOffer:
    lender: str
    rates: PlanRates


def offer_record(offer: PlanOffer) -> dict[str, str]:
    return {
        "lender": offer.lender,
        "fixed_rate": str(offer.rates.fixed_rate),
        "prime_margin": str(offer.rates.prime_margin),
        "linked_rate": str(offer.rates.linked_rate),
    }


def plan_figures(plan: EnginePlan) -> list[TrackFigures]:
    return [
        TrackFigures(
            track.rate_kind, track.rate, track.cpi_linked, track.principal, plan.term_months
        )
        for track in plan.tracks
    ]


def ceiling_missed(plan: EnginePlan, payment_ceiling: Decimal | None) -> str | None:
    """The line telling the person, after the plan's tracks are loaded, that its first payment is
    above payment_ceiling, which happens only at the longest term; None when no ceiling was
    given or the plan is within it."""
    if payment_ceiling is None or plan.first_payment <= payment_ceiling:
        return None
    payment = plan.first_payment.quantize(Decimal(1), ROUND_HALF_UP)
    return (
        f"לידיעתך, גם בתקופה הארוכה ביותר, {plan.term_months} חודשים, ההחזר החודשי הראשון "
        f"של המסלולים יחד הוא {shekels_text(payment)}, מעל להחזר המרבי שביקשת, "
        f"{shekels_text(payment_ceiling)}."
    )
