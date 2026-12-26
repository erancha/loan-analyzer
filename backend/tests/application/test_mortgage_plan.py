from decimal import Decimal

from loan_agent.application.mortgage_plan import PLAN_LENDER, ceiling_missed, plan_figures
from loan_agent.application.mortgage_text import TrackFigures, mortgage_text
from loan_agent.ports.engine import EnginePlan, PlannedTrack

PLAN = EnginePlan(
    240,
    (
        PlannedTrack("fixed", Decimal("4.62"), False, Decimal(300015)),
        PlannedTrack("prime", Decimal("0.6"), False, Decimal(299970)),
        PlannedTrack("fixed", Decimal("3.29"), True, Decimal(300015)),
    ),
    Decimal("5932.58"),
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
        "מסלול 2: פריים. הריבית פריים פלוס 0.6%. יתרת הקרן 299,970 ₪. נותרו 240 חודשים.",
        "מסלול 3: ריבית קבועה, צמוד למדד. הריבית 3.29%. יתרת הקרן 300,015 ₪. נותרו 240 חודשים.",
    ]


def test_a_plan_whose_first_payment_fits_its_ceiling_or_with_none_says_nothing_more() -> None:
    assert ceiling_missed(PLAN, None) is None
    assert ceiling_missed(PLAN, Decimal(6000)) is None
    assert ceiling_missed(PLAN, Decimal("5932.58")) is None


def test_a_plan_over_its_ceiling_says_so_with_its_first_payment() -> None:
    line = ceiling_missed(PLAN, Decimal(5000))
    assert line is not None
    assert line == (
        "לידיעתך, גם בתקופה הארוכה ביותר, 240 חודשים, ההחזר החודשי הראשון של המסלולים "
        "יחד הוא 5,933 ₪, מעל להחזר המרבי שביקשת, 5,000 ₪."
    )
