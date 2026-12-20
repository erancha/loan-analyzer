from decimal import Decimal

from loan_agent.application.mortgage_plan import PLAN_LENDER, plan_figures
from loan_agent.application.mortgage_text import TrackFigures, mortgage_text
from loan_agent.ports.engine import MortgagePlan, PlannedTrack

PLAN = MortgagePlan(
    240,
    (
        PlannedTrack("fixed", Decimal("4.62"), False, Decimal(300015)),
        PlannedTrack("prime", Decimal("0.6"), False, Decimal(299970)),
        PlannedTrack("fixed", Decimal("3.29"), True, Decimal(300015)),
    ),
)


def test_plan_figures_keep_the_engine_s_order_and_amounts() -> None:
    assert plan_figures(PLAN) == [
        TrackFigures("fixed", Decimal("4.62"), False, Decimal(300015), 240),
        TrackFigures("prime", Decimal("0.6"), False, Decimal(299970), 240),
        TrackFigures("fixed", Decimal("3.29"), True, Decimal(300015), 240),
    ]


def test_a_planned_mortgage_reads_as_the_sample_does() -> None:
    assert mortgage_text(PLAN_LENDER, plan_figures(PLAN)).split("\n\n") == [
        "מסלולי המשכנתא שלי בתכנון.",
        "מסלול 1: ריבית קבועה, לא צמוד. הריבית 4.62%. יתרת הקרן 300,015 ₪. נותרו 240 חודשים.",
        "מסלול 2: פריים, לא צמוד. הריבית פריים פלוס 0.6%. יתרת הקרן 299,970 ₪. נותרו 240 חודשים.",
        "מסלול 3: ריבית קבועה, צמוד למדד. הריבית 3.29%. יתרת הקרן 300,015 ₪. נותרו 240 חודשים.",
    ]
