"""turn-timing.sh's demo-mortgage scenarios plan the two folders the mortgage demo shows from one
offer, each market average plus 0.3, under two ceilings, and require every track to stand above
its average."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "tools" / "turn_timing.py"
_spec = importlib.util.spec_from_file_location("turn_timing", SCRIPT)
assert _spec is not None and _spec.loader is not None
turn_timing = importlib.util.module_from_spec(_spec)
# dataclasses resolves a class's annotations through its module's entry in sys.modules.
sys.modules["turn_timing"] = turn_timing
_spec.loader.exec_module(turn_timing)

ACCOUNT_DATA = {
    "mortgage_plan_rates": {"fixed_rate": "4.62", "linked_rate": "3.29", "prime_margin": "-0.59"}
}


@pytest.mark.parametrize(
    ("scenario", "ceiling"), [("demo-mortgage", "7500"), ("demo-mortgage-earlier", "5000")]
)
def test_demo_mortgage_plans_a_folder_from_an_offer_above_each_average(scenario, ceiling):
    folder, plan = turn_timing.SCENARIOS[scenario].steps

    assert (folder.method, folder.path, folder.takes_turn) == ("POST", "/folder", False)
    assert (plan.method, plan.path, plan.takes_turn) == ("POST", "/mortgage-plan", True)
    assert plan.all_above
    assert plan.body_from(ACCOUNT_DATA) == {
        "amount": "1000000",
        "prime_share": "33.33",
        "payment_ceiling": ceiling,
        "offer": {
            "lender": "בנק א'",
            "fixed_rate": "4.92",
            "prime_margin": "-0.29",
            "linked_rate": "3.59",
        },
    }


def test_a_table_with_a_track_not_above_its_average_is_a_problem():
    rows = [
        {"name": "מסלול 1", "against": "above"},
        {"name": "מסלול 2", "against": "similar"},
    ]

    assert turn_timing._above_average_problems([{"rows": rows[:1]}]) == []
    assert turn_timing._above_average_problems([{"rows": rows}]) == [
        "מסלול 2 is similar, not above its average"
    ]
    assert turn_timing._above_average_problems([]) == ["no comparison table followed the plan"]
