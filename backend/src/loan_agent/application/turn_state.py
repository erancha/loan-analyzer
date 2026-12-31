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
- For a rolling check, the block opens with the plan and what the sale at the end leaves, tells each
  part's amount, offers, example and awaiting offers, and gives the stored recommendation in full:
  each part's preferred option and the two payments together against the ceiling
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict
from datetime import date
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
    structure_text,
    summary,
    track_text,
    tracks_total,
)
from loan_agent.application.rolling_tools import awaiting_part
from loan_agent.domain.models import (
    PARTS,
    AwaitingOffer,
    BorrowingCheck,
    Check,
    Finances,
    LoanCheck,
    LoanRequest,
    MortgageFolder,
    NewCheck,
    Option,
    Part,
    Recommendation,
    RollingCheck,
    RollingRecommendation,
    TakenLoan,
    compares_options,
    part_of,
    part_of_track,
    shekels,
)
from loan_agent.ports.events import OPTION_SAVED, SCENARIO_SHOWN


async def turn_state(user_id: str, check_id: str, deps: ToolDeps) -> str:
    check = await deps.checks.get(user_id, check_id)
    finances = await deps.finances.get(user_id)
    recommendation = await deps.recommendations.latest(check_id)
    options = await deps.options.list(check_id)
    if isinstance(check, RollingCheck):
        return await _rolling_state(check, finances, options, deps)
    # A folder holds none of a loan's figures, and its block names them as absent.
    borrowing = check if isinstance(check, NewCheck | LoanCheck) else None
    loan = check.loan if isinstance(check, LoanCheck) else None
    term_months = check.term_months if isinstance(check, LoanCheck) else None
    return summary(
        {
            **_loan_state(check),
            **await _folder_tracks(check, deps),
            "term_months": term_months,
            **await _ceiling_and_finances(borrowing, finances, deps),
            "option_counts": _option_counts(options),
            "offers": _clauses(options),
            "awaiting_offers": "; ".join(
                _awaiting_clause(offer, loan, term_months)
                for offer in await deps.awaiting.list(check_id)
            )
            or None,
            "recommendation": _recommendation_state(recommendation, options, term_months),
            **_taken_state(await deps.taken.of_check(check_id), deps.clock().date()),
            "scenarios_shown": await _scenarios_shown(check_id, deps, _cheapest_of_all),
            "certainty_price": "; ".join(_certainty_clauses(options)) or None,
        }
    )


async def _rolling_state(
    check: RollingCheck, finances: Finances, options: Sequence[Option], deps: ToolDeps
) -> str:
    plan = check.plan
    # Key: the part. Value: its real offers and its example.
    held = {part: [option for option in options if part_of(option) == part] for part in PARTS}
    waiting = await deps.awaiting.list(check.id)
    parts: dict[str, object] = {}
    for part in PARTS:
        amount = plan.amount_of(part)
        parts |= {
            f"{part}_loan": f"{shekels(amount)} for {plan.months} months",
            f"{part}_offers": _clauses(option for option in held[part] if option.source == "offer"),
            f"{part}_example": _clauses(
                option for option in held[part] if option.source == "example"
            ),
            f"{part}_awaiting_offers": "; ".join(
                _awaiting_clause(offer, check.part_check(part).loan, plan.months)
                for offer in waiting
                if awaiting_part(offer) == part
            )
            or None,
        }
    left = plan.sale_price - plan.amount_of("balloon")
    return summary(
        {
            "rolling check": "no single loan; one purchase financed by two loans for the same "
            "months, the regular part and the balloon part",
            "goal": check.purpose,
            "plan": f"price {shekels(plan.price)}, own_capital {shekels(plan.own_capital)}, "
            f"sale_price {shekels(plan.sale_price)}, years {plan.months // 12}",
            "after_the_sale": f"the sale_price less the balloon loan leaves {shekels(left)}, the "
            "own_capital",
            **parts,
            **await _ceiling_and_finances(check, finances, deps),
            "option_counts": _option_counts(options),
            "recommendation": _rolling_recommendation_state(
                await deps.rolling_recommendations.latest(check.id), held
            ),
            "scenarios_shown": await _scenarios_shown(check.id, deps, _cheapest_by_part),
            "certainty_price": "; ".join(
                clause for part in PARTS for clause in _certainty_clauses(held[part])
            )
            or None,
        }
    )


def _clauses(options: Iterable[Option]) -> str | None:
    return "; ".join(map(_option_clause, options)) or None


def _rolling_recommendation_state(
    recommendation: RollingRecommendation | None, held: Mapping[Part, Sequence[Option]]
) -> str:
    """What the card shows, so a reply after a turn that ended on a card with no model call reads
    the recommendation made then."""
    if recommendation is None:
        return "none"
    clauses = []
    for part in PARTS:
        choice = recommendation.choice(part)
        if choice.preferred is None:
            (example,) = [option for option in held[part] if option.source == "example"]
            clauses.append(
                f"{part} part: no compared offer, the payment of {_payment_clause(example)} stands "
                "in as an example"
            )
            continue
        (preferred,) = [option for option in held[part] if option.id == choice.preferred]
        picked = "" if choice.person_choice is None else ", picked by the person"
        clauses.append(
            f"{part} part: preferred {_payment_clause(preferred)}{picked}, "
            f"alternative {_or_none(choice.alternative)}"
        )
    return f"{'; '.join(clauses)}; {_against_ceiling(recommendation)}"


def _payment_clause(option: Option) -> str:
    return (
        f"{option.id} (lender {_or_none(option.lender)}, highest monthly payment "
        f"{shekels(option.summary.peak_payment)})"
    )


def _against_ceiling(recommendation: RollingRecommendation) -> str:
    together, ceiling = shekels(recommendation.payment_together), recommendation.payment_ceiling
    stated = f"payment_together {together}"
    if ceiling is None:
        return f"{stated}, not checked against a ceiling"
    if not recommendation.above_ceiling:
        return f"{stated}, within the payment_ceiling of {shekels(ceiling)}"
    gap = together - shekels(ceiling)
    return f"{stated}, above the payment_ceiling of {shekels(ceiling)} by {gap}"


async def _ceiling_and_finances(
    check: BorrowingCheck | None, finances: Finances, deps: ToolDeps
) -> dict[str, object]:
    """The check's ceiling with its source and basis, and the person's finances; check is None for
    a folder, which holds no ceiling of a loan's."""
    return {
        "payment_ceiling": None if check is None else check.payment_ceiling,
        "ceiling_source": None if check is None else check.ceiling_source,
        "ceiling_basis": None if check is None else await _ceiling_basis(check, finances, deps),
        **finances_figures(finances),
    }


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


def _taken_state(taken: TakenLoan | None, today: date) -> dict[str, str]:
    """The loan the person confirmed taking, as it stands today; nothing while the check holds
    none."""
    if taken is None or taken.started_on is None:
        return {}
    standing = taken.standing(today)
    return {
        "taken_loan": _one_line(
            {
                "lender": taken.lender,
                "taken_on_offer": taken.offer_id,
                "terms": "other than the offer's" if taken.differs else "the offer's",
                "started_on": taken.started_on.isoformat(),
                "monthly_payment": shekels(taken.summary.first_payment),
                "months_left": standing.months_left,
                "balance_today": shekels(standing.balance),
                "note": "the check's loan, term and offers no longer change",
            }
        )
    }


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


def _certainty_clauses(options: Sequence[Option]) -> list[str]:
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


# A scenario table's rows.
_Rows = Sequence[Mapping[str, object]]


async def _scenarios_shown(
    check_id: str, deps: ToolDeps, cheapest: Callable[[_Rows], str]
) -> str | None:
    """The tables on the current options; cheapest words what a table's rows found."""
    tables = await deps.sink.since(check_id, SCENARIO_SHOWN, OPTION_SAVED)
    return "; ".join(_scenario_clause(table, cheapest) for table in tables) or None


def _cheapest_of_all(rows: _Rows) -> str:
    return f"cheapest {scenario_outcome(rows)}"


def _cheapest_by_part(rows: _Rows) -> str:
    """The cheapest of each part of a rolling check the table has rows of."""
    of_part: dict[Part, list[Mapping[str, object]]] = {part: [] for part in PARTS}
    for row in rows:
        (track,) = cast(Mapping[str, list[Mapping[str, object]]], row["loan"])["tracks"]
        of_part[part_of_track(track)].append(row)
    return ", ".join(
        f"cheapest of the {part} part {scenario_outcome(held)}"
        for part, held in of_part.items()
        if held
    )


def _scenario_clause(table: Mapping[str, object], cheapest: Callable[[_Rows], str]) -> str:
    """The scenario a table priced, each movement as its yearly figure and, when the person gave
    it as the last years, those years too, with what cheapest says of its rows."""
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
    return f"{', '.join(movements)}: {cheapest(cast(_Rows, table['rows']))}"


def _option_counts(options: Sequence[Option]) -> str:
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
    # The readings of one offer differ in rate and linkage alone, never in structure.
    structure = structure_text(offer.readings[0].track)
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
