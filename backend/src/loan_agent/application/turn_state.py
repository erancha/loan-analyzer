"""The truth about the check, built from the stores at every model call and never stored, so the
model reads what the page saved even when no tool was called to fetch it.

- turn_state: the loan, or for a mortgage folder, which has none, its open tracks as their own
  checks hold them with their totals; then the check's confirmed term, the payment ceiling and its
  source, the two caps a ceiling derived from the finances is the lower of, the check's finances
  with what is still missing, the finances of the person's latest other check, how many real offers
  and examples the check holds, the saved options with their price, the offers awaiting their lender
  with any balloon or grace period (one whose quote does not cover the check's loan amount and term
  says so), whether the recommendation was checked against a ceiling and whether it holds one option
  alone, the scenarios already shown on the current options with the option each found cheapest, and
  what a steady payment's certainty costs against each option of its term whose payment moves, as
  one short English block
"""

from collections.abc import Mapping
from dataclasses import asdict
from decimal import Decimal
from typing import cast

from loan_agent.application.check_tools import (
    NO_WORST_CASE,
    ToolDeps,
    finances_figures,
    grace_note,
    is_mortgage,
    open_tracks,
    price_text,
    scenario_outcome,
    shekels,
    structure_text,
    summary,
    track_text,
    tracks_total,
)
from loan_agent.domain.models import (
    AwaitingOffer,
    BorrowingCheck,
    Check,
    Finances,
    LoanCheck,
    LoanRequest,
    MortgageFolder,
    NewCheck,
    Option,
    Recommendation,
    compares_options,
)
from loan_agent.ports.events import OPTION_SAVED, SCENARIO_SHOWN


async def turn_state(user_id: str, check_id: str, deps: ToolDeps) -> str:
    check = await deps.checks.get(user_id, check_id)
    finances = await deps.finances.get(user_id)
    recommendation = await deps.recommendations.latest(check_id)
    options = await deps.options.list(check_id)
    # A folder holds none of a loan's figures, and its block names them as absent.
    borrowing = check if isinstance(check, NewCheck | LoanCheck) else None
    loan = check.loan if isinstance(check, LoanCheck) else None
    term_months = check.term_months if isinstance(check, LoanCheck) else None
    return summary(
        {
            **_loan_state(check),
            **await _folder_tracks(check, deps),
            "term_months": term_months,
            "payment_ceiling": None if borrowing is None else borrowing.payment_ceiling,
            "ceiling_source": None if borrowing is None else borrowing.ceiling_source,
            "ceiling_basis": None
            if borrowing is None
            else await _ceiling_basis(borrowing, finances, deps),
            **finances_figures(finances),
            "option_counts": _option_counts(options),
            "offers": "; ".join(map(_option_clause, options)) or None,
            "awaiting_offers": "; ".join(
                _awaiting_clause(offer, loan, term_months)
                for offer in await deps.awaiting.list(check_id)
            )
            or None,
            "recommendation": _recommendation_state(recommendation, options, term_months),
            "scenarios_shown": "; ".join(
                map(_scenario_clause, await deps.sink.since(check_id, SCENARIO_SHOWN, OPTION_SAVED))
            )
            or None,
            "certainty_price": "; ".join(_certainty_clauses(options)) or None,
        }
    )


def _loan_state(check: Check) -> dict[str, str]:
    if isinstance(check, MortgageFolder):
        return {"mortgage folder": "no loan; tracks loaded here open as checks of their own"}
    if isinstance(check, LoanCheck):
        return {"loan": _one_line(asdict(check.loan))}
    return {"loan": "none yet"}


async def _folder_tracks(check: Check, deps: ToolDeps) -> dict[str, str | None]:
    """The open tracks of check, a mortgage folder, with their totals; nothing for any other
    check."""
    if not isinstance(check, MortgageFolder):
        return {}
    tracks = await open_tracks(check, deps)
    if not tracks:
        return {"tracks": None, "tracks_total": None}
    plan = await deps.plans.of_folder(check.id)
    assert plan is not None, f"folder {check.id} holds tracks and no plan"
    ceiling = plan.terms.payment_ceiling
    return {
        "tracks": "; ".join(f"{name}: {_track_clause(held)}" for name, held in tracks),
        "tracks_total": tracks_total(held for _, held in tracks),
        "mortgage_payment_ceiling": "none stated"
        if ceiling is None
        else f"{shekels(ceiling)}, held against the tracks' first payments together",
    }


def _track_clause(held: Option) -> str:
    """A folder's track as the existing loan its check holds: its rate with the months to a rate
    change, the balance still owed, the months left, its payment, its total and its price."""
    (track,) = cast(list[Mapping[str, object]], held.loan["tracks"])
    rate = track_text(held)
    if "rate_changes_after_months" in track:
        rate += f", rate changes after {track['rate_changes_after_months']} months"
    figures = held.summary
    return (
        f"rate {rate}, balance {shekels(held.principal)}, months_left {_term(held)}, "
        f"first_payment {shekels(figures.first_payment)}, "
        f"total_paid {shekels(figures.total_paid)}, price ({price_text(held)})"
    )


async def _ceiling_basis(check: BorrowingCheck, finances: Finances, deps: ToolDeps) -> str | None:
    """The engine's two caps behind a ceiling derived from the finances, so the model can show
    the person the calculation; None for a stated ceiling or no ceiling. The engine is asked at
    every call because the check stores only the ceiling."""
    if check.ceiling_source != "finances":
        return None
    bounds = await deps.engine.assess(finances.engine_profile())
    return (
        f"the lower of {bounds.income_share:.0%} of net_fixed_income = "
        f"{bounds.ceiling_by_income_share} and {bounds.disposable_share:.0%} of "
        f"(net_fixed_income minus fixed_expenses) = {bounds.ceiling_by_disposable_income}"
    )


def _one_line(values: Mapping[str, object]) -> str:
    return ", ".join(summary(values).splitlines())


def _option_clause(option: Option) -> str:
    """The option's single track, marked when it is the person's existing loan, with its
    payments, its total and, for a payment that moves, the range of its total across the
    historical windows, all to the shekel. The payments are the first one, the highest on today's
    assumptions when the payment grows, and the highest in the worst historical window, so a
    steady payment is never set beside a first payment alone. With a grace period, the first
    payment is marked as interest alone and the payment after the period is named beside it."""
    figures = option.summary
    payments = f"first_payment {shekels(figures.first_payment)}"
    if figures.payment_after_grace is not None:
        payments += (
            f" {grace_note(option)}, payment_after_grace {shekels(figures.payment_after_grace)}"
        )
    if figures.peak_payment != figures.first_payment:
        payments += f", peak_payment {shekels(figures.peak_payment)}"
    if is_mortgage(option):
        history = f"worst_case {NO_WORST_CASE}"
    elif figures.total_paid_low is None or figures.total_paid_high is None:
        history = "total_paid_in_past_periods unchanging"
    else:
        # The engine reports the worst window and the range of totals together.
        assert figures.worst_peak_payment is not None
        assert figures.worst_start is not None and figures.worst_end is not None
        payments += (
            f", worst_past_payment {shekels(figures.worst_peak_payment)} "
            f"({figures.worst_start:%Y-%m} to {figures.worst_end:%Y-%m})"
        )
        history = (
            f"total_paid_in_past_periods {shekels(figures.total_paid_low)}-"
            f"{shekels(figures.total_paid_high)}"
        )
        if figures.total_paid_low > figures.total_paid:
            history += ", every one above total_paid"
        elif figures.total_paid_high < figures.total_paid:
            history += ", every one below total_paid"
    held = "the person's existing loan, " if option.existing else ""
    return (
        f"{option.id}: {held}source {option.source}, lender {_or_none(option.lender)}, "
        f"rate {track_text(option)}, term_months {_term(option)}, {payments}, "
        f"total_paid {shekels(figures.total_paid)}, {history}, price ({price_text(option)})"
    )


def _term(option: Option) -> object:
    (track,) = cast(list[Mapping[str, object]], option.loan["tracks"])
    return track["term_months"]


def _certainty_clauses(options: list[Option]) -> list[str]:
    """For each option whose payment never moves, against each option of its term whose payment
    moves: how far its total stands from the other's total on today's assumptions, and from the
    other's highest total in any historical window. The gaps are of the amounts rounded to the
    shekel, so they add up with the totals the person reads."""
    clauses = []
    for steady in options:
        if steady.summary.total_paid_high is not None or is_mortgage(steady):
            continue
        for moving in options:
            highest = moving.summary.total_paid_high
            if highest is None or _term(moving) != _term(steady):
                continue
            total = shekels(steady.summary.total_paid)
            clauses.append(
                f"{steady.id} ({_or_none(steady.lender)}) total_paid is "
                f"{_against(total - shekels(moving.summary.total_paid))} the total_paid of "
                f"{moving.id} ({_or_none(moving.lender)}) and "
                f"{_against(total - shekels(highest))} its highest total in past periods"
            )
    return clauses


def _against(gap: Decimal) -> str:
    if gap == 0:
        return "equal to"
    return f"{abs(gap)} {'above' if gap > 0 else 'below'}"


def _scenario_clause(table: Mapping[str, object]) -> str:
    """The scenario a table priced, each movement as its yearly figure and, when the person gave
    it as the last years, those years too, with the option it found cheapest."""
    scenario = cast(Mapping[str, object], table["scenario"])
    named = cast(list[str], table["named"])
    movements = []
    for movement in ("cpi", "prime"):
        per_year = f"{movement}_per_year {scenario[f'{movement}_per_year']}"
        years = scenario[f"{movement}_like_last_years"]
        if years is not None:
            per_year += f" (as over the last {years} years)"
        elif f"{movement}_per_year" not in named:
            per_year += " (default)"
        movements.append(per_year)
    rows = cast(list[Mapping[str, object]], table["rows"])
    return f"{', '.join(movements)}: cheapest {scenario_outcome(rows)}"


def _option_counts(options: list[Option]) -> str:
    offers = sum(1 for option in options if option.source == "offer")
    return f"real offers {offers}, examples {len(options) - offers}"


def _awaiting_clause(
    offer: AwaitingOffer, loan: LoanRequest | None, term_months: int | None
) -> str:
    kinds = "/".join(reading.kind for reading in offer.readings)
    clause = (
        f"{offer.id}: lender {offer.lender}, monthly_payment {_or_none(offer.monthly_payment)}, "
        f"readings {kinds}, likely {_or_none(offer.likely)}"
    )
    # Only a saved offer that went back to waiting has a structure, and it holds one reading.
    for reading in offer.readings:
        structure = structure_text(reading.track)
        if structure is not None:
            clause += f", {structure}"
    if loan is not None and not offer.covers(loan.amount, term_months):
        term = (
            f"{offer.term_months} months"
            if offer.max_term_months is None
            else f"up to {offer.max_term_months} months"
        )
        clause += (
            f", quoted for {offer.amount} over {term}, which does not cover the check: awaits "
            "the lender's answer on lending the loan amount for the check's term on the same terms"
        )
    return clause


def _or_none(value: object) -> str:
    """An optional value as the summary writes it."""
    return "none" if value is None else str(value)


def _recommendation_state(
    recommendation: Recommendation | None, options: list[Option], term_months: int | None
) -> str:
    """Unchecked means made on the loans' merits, while the check had no ceiling. A
    recommendation whose card holds one option alone evaluates it rather than ranking it."""
    if recommendation is None:
        return "none"
    state = "checked" if recommendation.checked else "unchecked"
    if not compares_options(options, recommendation.named_option_ids, term_months):
        state += ", of one option alone: evaluate it, never recommend it"
    return state
