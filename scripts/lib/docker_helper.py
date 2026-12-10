"""Prints the model's spend by UTC day, by kind of call and in total, the table of
scripts/docker-helper.sh --costs, from the rows tools/sql/model-costs.sql answers on stdin: one
per day and kind, its fields separated by |."""

import sys
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal


@dataclass
class Total:
    """Calls, tokens and dollars summed over one group of model calls."""

    calls: int = 0
    input_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    cost: Decimal = Decimal(0)

    def add(self, other: "Total") -> None:
        self.calls += other.calls
        self.input_tokens += other.input_tokens
        self.cache_read_tokens += other.cache_read_tokens
        self.cache_write_tokens += other.cache_write_tokens
        self.output_tokens += other.output_tokens
        self.reasoning_tokens += other.reasoning_tokens
        self.cost += other.cost


def parse(row: str) -> tuple[str, str, Total]:
    """The day, the kind and the sums of one row."""
    day, kind, calls, read_in, cache_read, cache_write, out, reasoning, cost = (
        row.split("|")
    )
    counts = (int(n) for n in (calls, read_in, cache_read, cache_write, out, reasoning))
    return day, kind, Total(*counts, Decimal(cost))


def summarize(rows) -> str:
    by_day: dict[str, Total] = defaultdict(Total)
    by_kind: dict[str, Total] = defaultdict(Total)
    total = Total()
    for row in rows:
        day, kind, sums = parse(row.rstrip("\n"))
        by_day[day].add(sums)
        by_kind[kind].add(sums)
        total.add(sums)
    header = (
        f"{'':<16}{'calls':>8}{'tokens in':>12}{'cache read':>12}{'cache write':>12}"
        f"{'tokens out':>12}{'reasoning':>12}{'cost $':>10}"
    )

    def row_line(label: str, t: Total) -> str:
        return (
            f"{label:<16}{t.calls:>8}{t.input_tokens:>12}{t.cache_read_tokens:>12}"
            f"{t.cache_write_tokens:>12}{t.output_tokens:>12}{t.reasoning_tokens:>12}"
            f"{t.cost:>10.4f}"
        )

    out = ["by day (UTC)", header, *(row_line(d, by_day[d]) for d in sorted(by_day))]
    out += ["", "by kind", header, *(row_line(k, by_kind[k]) for k in sorted(by_kind))]
    out += ["", row_line("total", total)]
    return "\n".join(out)


if __name__ == "__main__":
    print(summarize(sys.stdin))
