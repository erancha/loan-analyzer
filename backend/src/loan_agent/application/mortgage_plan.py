"""A mortgage the engine planned for an amount, as the figures a mortgage folder loads.

- PLAN_LENDER: the lender a planned mortgage's tracks name, since no bank offered them
- plan_figures(): the plan's tracks as the figures mortgage_text writes
"""

from loan_agent.application.mortgage_text import TrackFigures
from loan_agent.ports.engine import MortgagePlan

PLAN_LENDER = "תכנון"


def plan_figures(plan: MortgagePlan) -> list[TrackFigures]:
    return [
        TrackFigures(
            track.rate_kind, track.rate, track.cpi_linked, track.principal, plan.term_months
        )
        for track in plan.tracks
    ]
