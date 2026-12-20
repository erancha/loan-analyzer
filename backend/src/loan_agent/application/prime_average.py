"""The average margin on mortgage prime tracks, which no fetched series holds: how it reads.

- margin_text(): a margin and its month as a person reads them
"""

from loan_agent.ports.engine import PrimeMargin


def margin_text(held: PrimeMargin) -> str:
    """The margin with its sign after the word prime, and its month as MM/YYYY."""
    sign = "+" if held.margin >= 0 else "-"
    return f"פריים {sign}{abs(held.margin)}% לחודש {held.month:%m/%Y}"
