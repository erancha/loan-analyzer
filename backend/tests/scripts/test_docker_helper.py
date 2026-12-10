"""docker-helper.sh --costs prints the rows of model-costs.sql summed by UTC day, by kind and in
total."""

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "lib" / "docker_helper.py"
_spec = importlib.util.spec_from_file_location("docker_helper", SCRIPT)
assert _spec is not None and _spec.loader is not None
docker_helper = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(docker_helper)

ROWS = [
    "2026-11-20|turn|1|100|900|0|10|4|0.0005000000\n",
    "2026-11-21|retry turn|1|300|0|0|30|0|0.0040000000\n",
    "2026-11-21|turn|1|200|0|0|20|6|0.0010000000\n",
]


EXPECTED = """\
by day (UTC)
                   calls   tokens in  cache read cache write  tokens out   reasoning    cost $
2026-11-20             1         100         900           0          10           4    0.0005
2026-11-21             2         500           0           0          50           6    0.0050

by kind
                   calls   tokens in  cache read cache write  tokens out   reasoning    cost $
retry turn             1         300           0           0          30           0    0.0040
turn                   2         300         900           0          30          10    0.0015

total                  3         600         900           0          60          10    0.0055"""


def test_the_spend_is_summed_by_utc_day_by_kind_and_in_total() -> None:
    assert docker_helper.summarize(ROWS) == EXPECTED


def test_a_period_with_no_call_prints_zeros() -> None:
    *_, last = docker_helper.summarize([]).splitlines()
    assert last.split() == ["total", "0", "0", "0", "0", "0", "0", "0.0000"]
