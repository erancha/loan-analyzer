"""Check routes: create, list, read, clone and delete a person's checks, save the figures of a
check's panel, and send a message that starts a turn.

Core building blocks:
- account_router: GET /api/account-data, what the page loads once the person is signed in: their
  live checks, how many archived ones they hold, and the market rates every check's offers are
  set against; GET /api/archived-checks, the archived checks, which the page asks for when it
  shows them
- router: POST /api/checks, GET/DELETE /api/checks/{id}, POST /api/checks/{id}/clone, /archive,
  /restore and /folder, POST /api/checks/{id}/messages, /market-sample, /methods-question,
  /mortgage-plan, /offer-sample, /prime-average, /schedule, /statement,
  /statement-confirmation, /term-ceiling, /opening, /rolling,
  /term-confirmation and /unanswered, PUT /api/checks/{id}/finances and /term, PUT
  /api/checks/{id}/awaiting-offers/{awaiting_id} and its /amount
- register_error_handlers: another person's check answers 404 like an unknown one, as does an
  awaiting offer the check does not hold; a message, a clone, an archive, a folder, a delete, a
  finances save, a term save, a reading or an amount answer while a turn runs answers 409, as do a
  message, a folder, a finances save, a term save, a reading or an amount answer to an archived
  check, a second archive, a restore of a check that is open, a folder of a check that holds a loan
  or a message, an opening on a folder or a rolling check, a rolling plan on a check that is no
  longer new, a term, a term ceiling or a clone of a rolling check, and a mortgage plan outside a
  folder with no track; amounts that make no rolling plan answer 422 with the reason and the field
  at fault; figures,
  a term, a reading, an amount answer, an opening's loan, a form's offer that cannot be saved or the
  schedule of an option the check does not hold answer 422 with the reason, as does a prime average
  the engine refuses; a prime average from anyone but an admin answers 403; a message over the cap
  answers 429 with Retry-After
"""

import math
from collections.abc import Sequence
from decimal import ROUND_FLOOR, Decimal

from fastapi import APIRouter, FastAPI, HTTPException, Request, status
from fastapi.responses import JSONResponse

from loan_agent.application.check_tools import ToolError
from loan_agent.domain.errors import (
    AwaitingOfferNotFoundError,
    CheckArchivedError,
    CheckNotFoundError,
    CheckNotFreshError,
    CheckNotRestorableError,
    FinancesError,
    FolderHoldsNoLoanError,
    NotAdminError,
    NoTakenLoanError,
    NotOnRollingCheckError,
    PlanNeedsEmptyFolderError,
    StatementNeedsEmptyCheckError,
    StatementNotReadError,
    TakenLoanEndedError,
    TrackChangesInFolderError,
    TurnConflictError,
    TurnLimitError,
    UnreadablePdfError,
)
from loan_agent.domain.models import (
    Check,
    LoanCheck,
    Option,
    RollingCheck,
    RollingPlanError,
    TrackCheck,
    compares_options,
    plan_totals,
)
from loan_agent.domain.models import Recommendation as DomainRecommendation
from loan_agent.platform.api.auth import CurrentUser
from loan_agent.platform.api.schemas import (
    AccountData,
    AmountAnswer,
    ChatMessage,
    CheckSummary,
    CheckView,
    CreatedCheck,
    FinancesUpdate,
    HeldRolling,
    ListedLoan,
    MarketRates,
    Message,
    MortgagePlanRates,
    MortgagePlanRequest,
    Opening,
    PrimeAverage,
    ReadingConfirmation,
    RollingOpening,
    Schedule,
    StatementCorrection,
    TakenConfirmation,
    TermCeiling,
    TermConfirmation,
    TrackSummary,
    check_summary,
    check_view,
)
from loan_agent.platform.dependencies import AppDeps, Deps, Runner, get_deps
from loan_agent.ports.engine import EngineError, PrimeMargin

# The largest statement a person may upload; a bank's payoff statement is well under 1 MB.
MAX_STATEMENT_BYTES = 5 * 1024 * 1024

router = APIRouter(prefix="/api/checks")
account_router = APIRouter(prefix="/api")


async def _recommends_examples_only(
    deps: AppDeps, recommendation: DomainRecommendation | None
) -> bool:
    if recommendation is None:
        return False
    for option_id in recommendation.named_option_ids:
        option = await deps.options.get(recommendation.check_id, option_id)
        if option.source != "example":
            return False
    return True


async def _listed_loan(deps: AppDeps, check: LoanCheck, held: Option | None) -> ListedLoan:
    """What the list shows of check's loan; held is the option of the person's own loan, which a
    track's check holds."""
    recommendation = await deps.recommendations.latest(check.id)
    track = None
    recommends_plan_only = False
    if isinstance(check, TrackCheck) and held is not None:
        placed = await deps.plans.track(check.id)
        assert placed is not None, f"track {check.id} is in no plan"
        track = TrackSummary.of(held, placed)
        plan = await deps.plans.of_folder(check.folder_id)
        assert plan is not None, f"folder {check.folder_id} holds no plan"
        recommends_plan_only = (
            plan.terms.state == "planned"
            and recommendation is not None
            and recommendation.named_option_ids == (held.id,)
        )
    return ListedLoan(
        recommendation=recommendation,
        recommends_examples_only=await _recommends_examples_only(deps, recommendation),
        compares_options=recommendation is not None
        and compares_options(
            await deps.options.list(check.id), recommendation.named_option_ids, check.term_months
        ),
        awaiting=await deps.awaiting.list(check.id),
        track=track,
        recommends_plan_only=recommends_plan_only,
        taken=(await deps.taken.confirmed([check.id])).get(check.id),
    )


async def _held_rolling(deps: AppDeps, check: Check) -> HeldRolling | None:
    """What check holds as a rolling check; None for any other kind."""
    if not isinstance(check, RollingCheck):
        return None
    return HeldRolling(
        recommendation=await deps.rolling_recommendations.latest(check.id),
        awaiting=await deps.awaiting.list(check.id),
    )


async def _view(deps: AppDeps, check: Check) -> CheckView:
    return check_view(
        check,
        await deps.finances.get(check.user_id),
        await deps.options.list(check.id),
        await deps.recommendations.latest(check.id),
        await _held_rolling(deps, check),
    )


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_check(user: CurrentUser, runner: Runner) -> CreatedCheck:
    check = await runner.create(user)
    return CreatedCheck(id=check.id)


@account_router.get("/account-data")
async def account_data(user: CurrentUser, deps: Deps) -> AccountData:
    """The live checks newest first, with the count of the archived ones, which archived_checks
    serves; the market rates of a consumer loan and of a mortgage, and the averages the plan
    form's bank offer starts at, as the engine holds them at the request."""
    held = await deps.checks.list(user.id)
    live = [check for check in held if check.archived_at is None]
    market = await deps.engine.market_series(1)
    prime = market.prime[-1].value
    return AccountData(
        finances=await deps.finances.get(user.id),
        checks=await _summaries(deps, user.id, live),
        archived_count=len(held) - len(live),
        market_rates=_market_rates(market.consumer_rate, market.above_consumer_rate_from, prime),
        mortgage_market_rates=_market_rates(
            market.mortgage_fixed_rate, market.above_mortgage_fixed_rate_from, prime
        ),
        mortgage_plan_rates=MortgagePlanRates(
            fixed_rate=market.mortgage_fixed_rate,
            linked_rate=market.mortgage_linked_rate,
            prime_margin=(
                None
                if market.mortgage_prime_margin is None
                else market.mortgage_prime_margin.margin
            ),
        ),
    )


def _market_rates(average: Decimal, above_from: Decimal, prime: Decimal) -> MarketRates:
    return MarketRates(
        average=average,
        above_from=above_from,
        fixed_example=_down_to_half(average),
        prime_margin_example=max(_down_to_half(average - prime), _HALF_PERCENT),
    )


@account_router.get("/archived-checks")
async def archived_checks(user: CurrentUser, deps: Deps) -> list[CheckSummary]:
    """The archived checks newest first. They are apart from account_data so the page's load
    does not pay for checks the person keeps folded away."""
    held = await deps.checks.list(user.id)
    return await _summaries(
        deps, user.id, [check for check in held if check.archived_at is not None]
    )


async def _summaries(deps: AppDeps, user_id: str, checks: Sequence[Check]) -> list[CheckSummary]:
    """checks as the list shows them. A folder totals its tracks among checks, so a live folder
    totals its open tracks and an archived folder its archived ones."""
    spans = await deps.events.message_spans(user_id)
    finances = await deps.finances.get(user_id)
    loans: dict[str, ListedLoan] = {}
    # Key: a folder's id; value: its tracks' own loans as their checks price them.
    tracks: dict[str, list[Option]] = {}
    for check in checks:
        if not isinstance(check, LoanCheck):
            continue
        held = next(
            (option for option in await deps.options.list(check.id) if option.existing), None
        )
        loans[check.id] = await _listed_loan(deps, check, held)
        if isinstance(check, TrackCheck):
            assert held is not None, f"track {check.id} holds no loan of its own"
            tracks.setdefault(check.folder_id, []).append(held)
    return [
        check_summary(
            check,
            spans.get(check.id),
            finances,
            loans.get(check.id),
            await _held_rolling(deps, check),
            plan_totals(tracks[check.id]) if check.id in tracks else None,
        )
        for check in checks
    ]


_HALF_PERCENT = Decimal("0.5")


def _down_to_half(rate: Decimal) -> Decimal:
    """The rate rounded down to half a percent, written without a trailing zero."""
    halves = (rate / _HALF_PERCENT).to_integral_value(ROUND_FLOOR)
    return (halves * _HALF_PERCENT).normalize() + Decimal(0)


@router.get("/{check_id}")
async def get_check(check_id: str, user: CurrentUser, deps: Deps) -> CheckView:
    return await _view(deps, await deps.checks.get(user.id, check_id))


@router.post("/{check_id}/clone", status_code=status.HTTP_201_CREATED)
async def clone_check(check_id: str, user: CurrentUser, runner: Runner) -> CreatedCheck:
    clone = await runner.clone(user, check_id)
    return CreatedCheck(id=clone.id)


@router.post("/{check_id}/archive", status_code=status.HTTP_204_NO_CONTENT)
async def archive_check(check_id: str, user: CurrentUser, runner: Runner) -> None:
    await runner.archive(user, check_id)


@router.post("/{check_id}/restore", status_code=status.HTTP_204_NO_CONTENT)
async def restore_check(check_id: str, user: CurrentUser, runner: Runner) -> None:
    await runner.restore(user, check_id)


@router.post("/{check_id}/folder", status_code=status.HTTP_204_NO_CONTENT)
async def make_folder(check_id: str, user: CurrentUser, runner: Runner) -> None:
    """The person's skip of the opening card on a mortgage check: the check becomes a mortgage
    folder, which holds no loan, and a mortgage.folder event follows on its stream."""
    await runner.make_folder(user, check_id)


@router.put("/{check_id}/finances")
async def save_check_finances(
    check_id: str, body: FinancesUpdate, user: CurrentUser, runner: Runner, deps: Deps
) -> CheckView:
    """Saves through the same path as the model's tool, so the ceiling derived from complete
    figures is stored with them."""
    return await _view(deps, await runner.save_finances(user, check_id, body.sent()))


@router.post("/{check_id}/mortgage-plan", status_code=status.HTTP_202_ACCEPTED)
async def send_mortgage_plan(
    check_id: str, body: MortgagePlanRequest, user: CurrentUser, runner: Runner
) -> None:
    """The folder's plan form: the engine plans a mortgage for the amount, and its tracks load
    into the folder with no model call, the plan's text stored as the person's message; they
    arrive on the event stream as a confirmed statement's tracks do. 409 for a check that is no
    folder or a folder that holds a track, 422 with the reason for a plan the engine refuses, and
    otherwise the errors of a message."""
    await runner.send_mortgage_plan(
        user,
        check_id,
        body.amount,
        body.prime_share,
        term_months=body.term_months,
        payment_ceiling=body.payment_ceiling,
        offer=None if body.offer is None else body.offer.planned(),
    )


@router.post("/{check_id}/statement", status_code=status.HTTP_202_ACCEPTED)
async def send_statement(
    check_id: str, request: Request, user: CurrentUser, runner: Runner
) -> None:
    """The person's payoff statement, a PDF as the request's body. Its text is read by a model
    call of its own, counted as a message, and the tracks read arrive on the event stream as
    statement.read for the person's confirmation; the file is not kept. 413 for a body over
    MAX_STATEMENT_BYTES, 422 with reason for a file with no text to read, 409 for a check a
    mortgage cannot start in, and otherwise the errors of a message."""
    declared = request.headers.get("content-length")
    if declared is not None and int(declared) > MAX_STATEMENT_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE)
    data = await request.body()
    if len(data) > MAX_STATEMENT_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE)
    await runner.send_statement(user, check_id, data)


@router.put("/{check_id}/statement", status_code=status.HTTP_204_NO_CONTENT)
async def correct_statement(
    check_id: str, body: StatementCorrection, user: CurrentUser, runner: Runner
) -> None:
    """The tracks of the statement last read as the person corrected them on its card. They
    arrive on the event stream as a statement.read with revised true, each track's payment
    checked again; no turn runs and no message is counted. 409 for a check with no read
    statement or a folder that holds a track."""
    await runner.correct_statement(user, check_id, [track.corrected() for track in body.tracks])


@router.post("/{check_id}/statement-confirmation", status_code=status.HTTP_202_ACCEPTED)
async def confirm_statement(check_id: str, user: CurrentUser, runner: Runner) -> None:
    """The person's confirmation of the tracks read from their statement: they load into the
    folder with no model call, uncounted, and arrive on the event stream as a planned
    mortgage's do. 409 for a check with no read statement or a folder that holds a track, and
    otherwise the errors of a message."""
    await runner.confirm_statement(user, check_id)


@router.post("/{check_id}/term-ceiling", status_code=status.HTTP_202_ACCEPTED)
async def send_term_ceiling(
    check_id: str, body: TermCeiling, user: CurrentUser, runner: Runner
) -> None:
    """A ceiling typed on the term card: saved as stated, and the term card for it follows on
    the event stream with its term saved. A check with no option and no awaiting offer then gets
    the offer form with no model call, any other a model turn. The errors are a message's."""
    await runner.send_term_ceiling(user, check_id, body.text, body.payment_ceiling)


@router.put("/{check_id}/term", status_code=status.HTTP_204_NO_CONTENT)
async def confirm_term(
    check_id: str, body: TermConfirmation, user: CurrentUser, runner: Runner
) -> None:
    """The term the person confirms on the term card, and a ceiling typed beside it, saved before
    the line that tells the model, so the model reads them as set rather than judging the line."""
    await runner.save_term(user, check_id, body.term_months, body.payment_ceiling)


@router.put("/{check_id}/awaiting-offers/{awaiting_id}", status_code=status.HTTP_204_NO_CONTENT)
async def confirm_reading(
    check_id: str, awaiting_id: str, body: ReadingConfirmation, user: CurrentUser, runner: Runner
) -> None:
    """The reading the person confirms on an awaiting offer's card, saved as their offer before
    the line that tells the model, so the recommendation updates on a saved offer."""
    await runner.confirm_reading(user, check_id, awaiting_id, body.reading)


@router.put(
    "/{check_id}/awaiting-offers/{awaiting_id}/amount", status_code=status.HTTP_204_NO_CONTENT
)
async def answer_amount(
    check_id: str, awaiting_id: str, body: AmountAnswer, user: CurrentUser, runner: Runner
) -> None:
    """The lender's answer to an offer whose quote does not cover the check's loan amount and
    term, given on its card: the offer saved at them, or dropped, before the line that tells the
    model."""
    await runner.answer_amount(user, check_id, awaiting_id, body.covers, body.reading)


@router.delete("/{check_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_check(check_id: str, user: CurrentUser, runner: Runner) -> None:
    await runner.delete(user, check_id)


@router.post("/{check_id}/messages", status_code=status.HTTP_202_ACCEPTED)
async def send_message(check_id: str, body: ChatMessage, user: CurrentUser, runner: Runner) -> None:
    """Accepted once the message is stored; the reply arrives on the check's event stream. An
    offer from the form is saved first, and 422 with the reason when it cannot be."""
    if body.offer is None:
        assert body.text is not None, "ChatMessage holds text or an offer"
        await runner.send(user, check_id, body.text)
        return
    offer = body.offer
    tracks = [
        {"rate_kind": t.rate_kind, "rate": str(t.rate), "cpi_linked": t.cpi_linked}
        for t in offer.tracks
    ]
    await runner.send_offer(
        user,
        check_id,
        offer.line,
        offer.lender,
        tracks,
        offer.max_term_months,
        offer.method,
        offer.grace_months,
    )


@router.post("/{check_id}/offer-sample", status_code=status.HTTP_202_ACCEPTED)
async def send_offer_sample(
    check_id: str, body: Message, user: CurrentUser, runner: Runner
) -> None:
    """The page's offer chip, answered with the offer form and no model call; the form arrives on
    the event stream as a question does, and the errors are a message's."""
    await runner.send_offer_sample(user, check_id, body.text)


@router.post("/{check_id}/market-sample", status_code=status.HTTP_202_ACCEPTED)
async def send_market_sample(
    check_id: str, body: Message, user: CurrentUser, runner: Runner
) -> None:
    """The page's market-data sample, answered from the market data with no model call; the
    answer arrives on the event stream as a reply does, and the errors are a message's."""
    await runner.send_market_sample(user, check_id, body.text)


@router.post("/{check_id}/methods-question", status_code=status.HTTP_202_ACCEPTED)
async def send_methods_question(
    check_id: str, body: Message, user: CurrentUser, runner: Runner
) -> None:
    """The question on how the two repayment methods differ, from the link an option's card
    offers or typed as given, answered with one fixed text and no model call; the answer arrives
    on the event stream as a reply does, and the errors are a message's."""
    await runner.send_methods_question(user, check_id, body.text)


@router.post("/{check_id}/prime-average", status_code=status.HTTP_202_ACCEPTED)
async def send_prime_average(
    check_id: str, body: PrimeAverage, user: CurrentUser, runner: Runner
) -> None:
    """The prime average form's margin and month, from an admin: the engine records them and a
    fixed reply follows on the event stream with no model call. The errors are a message's, 403
    for anyone but an admin, and 422 with the reason for a figure the engine refuses."""
    await runner.send_prime_average(user, check_id, body.text, PrimeMargin(body.margin, body.month))


@router.post("/{check_id}/schedule", status_code=status.HTTP_202_ACCEPTED)
async def send_schedule(check_id: str, body: Schedule, user: CurrentUser, runner: Runner) -> None:
    """The person's click on an option's total, answered with its repayment schedule and no
    model call; the table arrives on the event stream, and the errors are a message's."""
    await runner.send_schedule(user, check_id, body.text, body.option_id)


@router.post("/{check_id}/taken", status_code=status.HTTP_202_ACCEPTED)
async def send_taken(
    check_id: str, body: TakenConfirmation, user: CurrentUser, runner: Runner
) -> None:
    """The person's confirmation of the loan they reported taking, with the day of its first
    payment and, when they gave it, the day it was paid out, answered with the line that records
    it and no model call; the loan arrives on the event stream, and the errors are a message's."""
    await runner.send_taken(user, check_id, body.text, body.started_on, body.paid_out_on)


@router.delete("/{check_id}/taken", status_code=status.HTTP_204_NO_CONTENT)
async def withdraw_taken(check_id: str, user: CurrentUser, runner: Runner) -> None:
    """Takes back the check's report of a taken loan, confirmed or awaiting confirmation, so
    the check compares its offers again; refused once every payment of the loan fell due."""
    await runner.withdraw_taken(user, check_id)


@router.post("/{check_id}/opening", status_code=status.HTTP_202_ACCEPTED)
async def send_opening(check_id: str, body: Opening, user: CurrentUser, runner: Runner) -> None:
    """The opening card's goal and amount, saved as the check's loan before the line is stored;
    the term card follows on the event stream with no model call. The errors are a message's,
    and 422 with the reason for a loan that cannot be saved."""
    await runner.send_opening(
        user, check_id, body.text, body.purpose, body.amount, mortgage=body.mortgage
    )


@router.post("/{check_id}/rolling", status_code=status.HTTP_202_ACCEPTED)
async def send_rolling(
    check_id: str, body: RollingOpening, user: CurrentUser, runner: Runner
) -> None:
    """The opening card's four amounts of a rolling check, saved as its plan, with an example
    for each of the two loans, before the line is stored; a fixed reply follows on the event stream
    with no model call. The errors are a message's, 409 for a check that is no longer new, and 422
    with the reason for examples the engine refuses, or with the reason and the field at fault for
    amounts that make no plan."""
    await runner.send_rolling(
        user,
        check_id,
        body.text,
        body.price,
        body.own_capital,
        body.years,
        body.sale_price,
        body.purpose,
    )


@router.post("/{check_id}/rolling-chat", status_code=status.HTTP_202_ACCEPTED)
async def send_rolling_chat(
    check_id: str, body: Message, user: CurrentUser, runner: Runner
) -> None:
    """The opening card's request to build a rolling plan in the chat; the plan's first question
    follows on the event stream with no model call, and the messages after it collect the figures.
    The errors are a message's, and 409 for a check that is no longer new."""
    await runner.send_rolling_chat(user, check_id, body.text)


@router.post("/{check_id}/term-confirmation", status_code=status.HTTP_202_ACCEPTED)
async def send_term_confirmation(
    check_id: str, body: Message, user: CurrentUser, runner: Runner
) -> None:
    """The line of a term PUT /term saved; a check with no option and no awaiting offer gets the
    offer form on the event stream with no model call, after the card of a term the person
    typed, any other a model turn. The errors are a message's."""
    await runner.send_term_confirmation(user, check_id, body.text)


@router.post("/{check_id}/unanswered", status_code=status.HTTP_202_ACCEPTED)
async def send_unanswered(check_id: str, body: Message, user: CurrentUser, runner: Runner) -> None:
    """A line nothing answers (a skip of the ceiling question or of the term card, the offer
    form's no-offer choice), stored as the person's message with no model call and no reply; the
    errors are a message's."""
    await runner.send_unanswered(user, check_id, body.text)


def register_error_handlers(app: FastAPI) -> None:
    async def not_found(request: Request, error: Exception) -> JSONResponse:
        assert isinstance(error, CheckNotFoundError)
        return JSONResponse({"detail": "no such check"}, status_code=status.HTTP_404_NOT_FOUND)

    async def no_taken_loan(request: Request, error: Exception) -> JSONResponse:
        assert isinstance(error, NoTakenLoanError)
        return JSONResponse(
            {"detail": "no such report of a taken loan"}, status_code=status.HTTP_404_NOT_FOUND
        )

    async def awaiting_not_found(request: Request, error: Exception) -> JSONResponse:
        assert isinstance(error, AwaitingOfferNotFoundError)
        return JSONResponse(
            {"detail": "no such awaiting offer"}, status_code=status.HTTP_404_NOT_FOUND
        )

    async def conflict(request: Request, error: Exception) -> JSONResponse:
        assert isinstance(
            error,
            TurnConflictError
            | CheckArchivedError
            | CheckNotRestorableError
            | CheckNotFreshError
            | PlanNeedsEmptyFolderError
            | StatementNeedsEmptyCheckError
            | StatementNotReadError
            | FolderHoldsNoLoanError
            | NotOnRollingCheckError
            | TakenLoanEndedError
            | TrackChangesInFolderError,
        )
        return JSONResponse(
            {"detail": str(error), "check_id": error.check_id},
            status_code=status.HTTP_409_CONFLICT,
        )

    async def unsavable(request: Request, error: Exception) -> JSONResponse:
        """The message names the figure at fault, or what the engine or a tool refused."""
        assert isinstance(error, FinancesError | EngineError | ToolError)
        return JSONResponse(
            {"detail": str(error)}, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT
        )

    async def no_plan(request: Request, error: Exception) -> JSONResponse:
        """field is the request's field at fault, for the page to mark its box."""
        assert isinstance(error, RollingPlanError)
        return JSONResponse(
            {"detail": str(error), "field": error.field},
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    async def unreadable(request: Request, error: Exception) -> JSONResponse:
        """reason tells the page which line to show the person."""
        assert isinstance(error, UnreadablePdfError)
        return JSONResponse(
            {"detail": "the file holds no text to read", "reason": error.reason},
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    async def over_limit(request: Request, error: Exception) -> JSONResponse:
        assert isinstance(error, TurnLimitError)
        wait = error.next_allowed - get_deps(request).clock()
        return JSONResponse(
            {"detail": str(error), "next_allowed": error.next_allowed.isoformat()},
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            headers={"Retry-After": str(math.ceil(wait.total_seconds()))},
        )

    async def not_admin(request: Request, error: Exception) -> JSONResponse:
        assert isinstance(error, NotAdminError)
        return JSONResponse({"detail": "admins only"}, status_code=status.HTTP_403_FORBIDDEN)

    app.add_exception_handler(NotAdminError, not_admin)
    app.add_exception_handler(CheckNotFoundError, not_found)
    app.add_exception_handler(AwaitingOfferNotFoundError, awaiting_not_found)
    app.add_exception_handler(NoTakenLoanError, no_taken_loan)
    app.add_exception_handler(TurnConflictError, conflict)
    app.add_exception_handler(CheckArchivedError, conflict)
    app.add_exception_handler(CheckNotRestorableError, conflict)
    app.add_exception_handler(CheckNotFreshError, conflict)
    app.add_exception_handler(FolderHoldsNoLoanError, conflict)
    app.add_exception_handler(TakenLoanEndedError, conflict)
    app.add_exception_handler(NotOnRollingCheckError, conflict)
    app.add_exception_handler(TrackChangesInFolderError, conflict)
    app.add_exception_handler(PlanNeedsEmptyFolderError, conflict)
    app.add_exception_handler(StatementNeedsEmptyCheckError, conflict)
    app.add_exception_handler(StatementNotReadError, conflict)
    app.add_exception_handler(UnreadablePdfError, unreadable)
    app.add_exception_handler(FinancesError, unsavable)
    app.add_exception_handler(EngineError, unsavable)
    app.add_exception_handler(ToolError, unsavable)
    app.add_exception_handler(RollingPlanError, no_plan)
    app.add_exception_handler(TurnLimitError, over_limit)
