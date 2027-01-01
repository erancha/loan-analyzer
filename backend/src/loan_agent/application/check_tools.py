"""The agent's own tools for one check: what the model calls to save the loan, its term, its
payment ceiling, the person's finances and the offers they received, and to put a question, a
chart or a table on the person's screen, with the recommendation code makes from what is saved.

- ToolDeps: the ports, the clock and the id generator the tools act through
- OfferTools: the tools on a loan's offers and examples, which a check's loan and each part of a
  rolling check share: it saves, reads and prices offers, and settles those awaiting a lender
- CheckTools: OfferTools on a check's loan, with the tools of the whole check (its amount, term,
  ceiling, finances, recommendation, scenarios, taken loan and mortgage tracks) and the saves code
  makes on it without a model call. A save returns a compact key: value summary for the model and
  emits an event for the page; a question emits it and returns ASKED_RESULT, after which the turn
  ends. A new loan amount or term withdraws the recommendation, and each real offer follows it:
  one its lender's quote covers is priced again, one whose grace period reaches the term leaves
  the check, and any other waits for its lender's answer, so the options compared are always of
  one amount and one term
- TermChange, DroppedOffer: what a saved term did to the real offers, and an offer that left
- recommendation_due and recommend: whether the person's card no longer describes the check, and
  the recommendation that brings it up to date with no model call: the person's choice while it
  fits the ceiling, else the cheapest in total of the options that fit it, else the lowest
  payment today, with the remedy to offer
- Reading an offer described in words: read_offer prices its readings with the engine and, by
  offer_reading's decision, saves the one its payment fits, keeps it awaiting its lender with
  the readings its card shows, or reports its type unrecognized; confirm_reading and
  answer_amount settle an awaiting offer by the person's choice and by its lender's answer
- add_mortgage_tracks: in a mortgage folder, a mortgage check of the person's per track of a
  mortgage they already hold, each loaded by loaded_tracks with its loan, term, the track as an
  offer marked as the existing loan, and code's recommendation; MORTGAGE_PURPOSE is every
  mortgage check's purpose
- sum_tracks, TrackCondition, open_tracks, tracks_total: for a mortgage folder, the tool that
  totals the open tracks the model names and the other open tracks; a limit on a track's figure,
  which the tool compares so that it totals only the named tracks within every limit; the
  folder's open tracks as their own checks hold them; and the balance, first payment and total
  paid of a set of tracks added in code
- refinance_at_average: for a mortgage folder, the tool that prices each named track whose rate
  is above the market's average at that average, with the difference in the total paid; in a
  folder planned from a bank's offer, it weighs that offer
- ask_prime_average: the form an admin enters the average margin on mortgage prime tracks in
- track_statement, track_statements: the tool that returns the lines the person pasted about
  the open tracks the model names, and each track's lines as its check stores them
- holds_option, scenario_offer_next, scenario_outcome: what the runner and the turn state read
  of a check: whether it holds an option or an awaiting offer, the movement no scenario table
  named yet, and the option a scenario table found cheapest
- ENGLISH_WORD, english_words: what marks text the person would see as not Hebrew, and the
  English words of a reply that the person did not write themselves
- summary, finances_figures, shekels, price_text, track_text, structure_text: the key: value text
  the model reads, and an option's price and track, and a track's balloon or grace period, as that
  text states them
- min_term, max_term: the shortest and longest term the engine prices a check's loan at
- goal_argument, ceiling_argument: a loan's goal and a payment ceiling as a tool saves them, each
  refused when it is out of its limits
- READING_ON_SCREEN, STATUS_ON_SCREEN, DROPPED_ON_SCREEN, TRACKS_ON_SCREEN: the results that
  tell the model the screen already showed the outcome
"""

import operator
import re
from abc import ABC, abstractmethod
from calendar import monthrange
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from typing import Any, Final, Literal, cast, get_args

from loan_agent.application.finances_saving import save_finances
from loan_agent.application.loaded_tracks import (
    MAX_TRACKS,
    LoadedTrack,
    Skipped,
    SkipReason,
    loaded_track,
    mortgage_lender,
    payment_differs,
    track_excerpt,
)
from loan_agent.application.market_answer import chart_data
from loan_agent.application.mortgage_text import shekels_text
from loan_agent.application.offer_reading import decide
from loan_agent.application.schedule_table import interest_total, schedule_table
from loan_agent.application.tool_arguments import (
    MAX_MORTGAGE_TERM,
    MAX_TERM,
    MIN_MORTGAGE_TERM,
    MIN_TERM,
    ToolError,
    decimal_argument,
    require_named_lender,
)
from loan_agent.domain.errors import (
    AwaitingOfferNotFoundError,
    FinancesError,
    LoanError,
    NoTakenLoanError,
    TakenLoanEndedError,
)
from loan_agent.domain.models import (
    FIRST_PAYMENT_TARGET,
    HELD_TERMS,
    PURPOSE_MAX_LENGTH,
    AwaitingOffer,
    BorrowingCheck,
    Check,
    Finances,
    LoanCheck,
    LoanRequest,
    MortgageFolder,
    NewCheck,
    Option,
    OptionFigures,
    OptionPrice,
    OptionSource,
    Part,
    PlanTerms,
    RateAgainstMarket,
    Reading,
    ReadingKind,
    Recommendation,
    RollingCheck,
    TakenLoan,
    TypeWord,
    compares_options,
    grace_months_of,
    part_of,
    payments_made,
    plan_totals,
    quote_covers,
    shekels,
    whole_balloon,
    within_ceiling,
)
from loan_agent.ports.engine import (
    EngineError,
    LoanEngine,
    MarketPoint,
    PaymentsAhead,
    ProposedTerm,
    ScenarioFigures,
    Simulation,
)
from loan_agent.ports.events import (
    CEILING_SET,
    CHART_SHOWN,
    EXAMPLES_REMOVED,
    LOAN_SET,
    MESSAGE_COUNTED,
    MESSAGE_USER,
    MORTGAGE_TERMS_CHANGED,
    MORTGAGE_TRACKS_ADDED,
    OFFER_AWAITING,
    OFFER_DROPPED,
    OFFER_IDENTIFIED,
    OFFER_SETTLED,
    OFFER_UNRECOGNIZED,
    OPTION_SAVED,
    OPTIONS_REMOVED,
    QUESTION_ASKED,
    RECOMMENDATION_PRESENTED,
    REFINANCE_RECALLED,
    REFINANCE_SHOWN,
    SCENARIO_RECALLED,
    SCENARIO_SHOWN,
    STATUS_SHOWN,
    TAKEN_CONFIRMED,
    TAKEN_PROPOSED,
    TAKEN_WITHDRAWN,
    TERM_SET,
    TRACK_LOADED,
    EventSink,
)
from loan_agent.ports.repositories import (
    AwaitingOfferRepository,
    CheckRepository,
    FinancesRepository,
    MortgagePlanRepository,
    OptionRepository,
    RecommendationRepository,
    RollingRecommendationRepository,
    TakenLoanRepository,
    Transaction,
)

ChartSeries = Literal["prime", "cpi"]
_CHART_SERIES: tuple[str, ...] = get_args(ChartSeries)
# The movements a scenario form simulates, in the order they are offered.
ScenarioMovement = Literal["prime", "cpi"]
_SCENARIO_MOVEMENTS: tuple[ScenarioMovement, ...] = get_args(ScenarioMovement)

# The step of the engine's term searches (TERM_STEP of its assumptions): lenders quote terms in
# whole half-years, so a comparison of terms moves by it too.
TERM_STEP = 6


def min_term(loan: LoanRequest) -> int:
    """The shortest term the engine prices the check's loan at."""
    return MIN_MORTGAGE_TERM if loan.mortgage else MIN_TERM


def max_term(loan: LoanRequest) -> int:
    """The longest term the engine prices the check's loan at."""
    return MAX_MORTGAGE_TERM if loan.mortgage else MAX_TERM


# The purpose of every mortgage check, as the opening card's mortgage goal sends it.
MORTGAGE_PURPOSE = "משכנתא"


TermDirection = Literal["shorter", "longer"]
TrackFigure = Literal["balance", "months_left", "first_payment", "total_paid"]
Comparison = Literal[">", ">=", "<", "<="]

# The share of the ceiling by which a shorter term's highest payment today may pass it and still
# be offered, with the excess stated: a ceiling the person names is a round figure, so a payment a
# few shekels above it is theirs to accept or decline.
CEILING_NEAR_MISS = Decimal("0.01")

# How many terms a comparison shows beside the current one.
_COMPARED_TERMS = 2

# A balloon on the whole loan pays the same each month at any term, so its comparison shows what
# each whole year of it costs.
_BALLOON_TERM_STEP = 12

ASKED_RESULT = (
    "The question is on the person's screen and this turn ends here; their answer arrives as the "
    "next message."
)

READING_ON_SCREEN = (
    "The screen showed the person what this offer may mean, or that its type was not "
    "recognized, with what to ask the lender: the check's loan amount when the offer was quoted "
    "for less, and the check's term when it was quoted for another. Write nothing about it."
)

TAKEN_ON_SCREEN = (
    "The screen showed the person the loan as its lender approved it beside the offer, to confirm "
    "with the day the loan started, and this turn ends here. Write nothing about it."
)

STATUS_ON_SCREEN = (
    "The screen showed the person where the check stands and the next step, and this turn ends "
    "here. Write nothing about it."
)

TRACKS_ON_SCREEN = (
    "The screen showed the person the checks created for their mortgage tracks, each with its "
    "loan, term, offer and evaluation, and every track not loaded with its reason. Write nothing "
    "about it."
)

DROPPED_ON_SCREEN = (
    "The screen told the person this offer does not cover the check's loan amount and term, so "
    "it does not enter the comparison, and the offer left the check; do not repeat it. Say in "
    "one line what "
    "comes next: another lender's offer, or the comparison of the offers the check holds."
)

# What a tool that saves or needs the loan answers on a mortgage folder, which never holds one.
FOLDER_HOLDS_NO_LOAN = (
    "this check is a mortgage folder and holds no loan; nothing was saved. Never ask the person "
    "for a loan amount here: a mortgage loads from the payoff statement they upload, and a "
    "question about the mortgage or its tracks is answered from the "
    "tracks and tracks_total lines of the state message, in words, with a total of some of the "
    "tracks from sum_tracks"
)

# What add_mortgage_tracks answers in a check that is not a mortgage folder, the only check that
# stands for a whole mortgage and so the only one tracks load in.
TRACKS_NEED_FOLDER = (
    "this check is not a mortgage folder, and tracks load only in one; no check was created. "
    "Do not call add_mortgage_tracks again in this check. Tell the person in one line, as the "
    "prompt words it, to open a mortgage folder and paste the tracks there"
)

# The question fields whose answer only set_loan saves, which a mortgage folder refuses.
LOAN_FIELDS = frozenset({"amount", "purpose"})

# Code recommends once a step's tools have run, before the model's next call, so the model reads
# the new recommendation's result right after these.
RECOMMENDED_NEXT = (
    "the card's recommendation is made again from the saved options, and its result, under "
    "recommend, follows this one: write the reply from it"
)

# A lender's offer is for the amount it quoted, so a larger loan amount waits on its answer.
_OFFERS_AWAIT_THE_AMOUNT = (
    "the recommendation of the previous amount was withdrawn, and each real offer of the previous "
    "amount now waits on the person's screen, which asks whether its lender lends the new amount "
    "on the same terms; never save such an offer at the new amount yourself. Do not repeat the "
    "screen: say in one line that the check is now on the new amount"
)

_LONGER_TERMS_FOLLOW = (
    "The preferred offer's lender allows up to {longest} months: after your reply the screen "
    "shows a card that prices this offer at the longer terms, each against the ceiling, and the "
    "person chooses one there. Call no ask, ask_term or compare_terms for it, offer no term or "
    "amount yourself, and the reply says nothing of the longer terms"
)

# An equal-principal payment falls every month, so it passes a ceiling only in its first months.
_FALLING_PAYMENT = (
    " The preferred option is repaid by equal principal, so its payment falls with time: "
    "{first} in the first month and {last} in the last, {within}. Add one sentence saying so "
    "with these figures, and that the person may instead raise the payment ceiling to {raised}; "
    "state it with no ask, and call set_ceiling only once the person chooses it."
)

# A lender's offer is for the term it quoted, so another term waits on its answer.
OFFERS_AWAIT_THE_TERM = (
    "these real offers were quoted for another term, so each left the options and now waits on "
    "the person's screen, which asks whether its lender lends for the new term on the same "
    "terms; never save such an offer at the new term yourself, and do not repeat the screen"
)

# A grace period that reaches the check's term leaves no month in which the loan is repaid.
_GRACE_REACHES_TERM = (
    "in the grace period only the interest is paid, and it is as long as the check's term or "
    "longer, so the offer cannot be compared at this term"
)

_OFFERS_DROPPED = (
    f"{_GRACE_REACHES_TERM} and left the check. The person's screen shows this on a card. Say in "
    "one sentence of your reply which offer left the check and why, and that they may enter it "
    "again {back}; do not save it again yourself"
)

# A lender who lends an amount lends less on the same terms, as read_offer saves an offer quoted
# for more than the loan.
_REPRICED = (
    "the recommendation of the previous amount was withdrawn, and the real offers were saved "
    f"again at the new amount; {RECOMMENDED_NEXT}"
)

_RECOMMEND_FOR_THE_AMOUNT = (
    f"the recommendation of the previous amount was withdrawn; {RECOMMENDED_NEXT}"
)

_EXAMPLES_OF_THE_AMOUNT = (
    "the recommendation of the previous amount was withdrawn; call save_examples in this turn, "
    "and the recommendation is made from them"
)

_RECHECK_THE_RECOMMENDATION = (
    f"the check's recommendation was made before this ceiling, so it is checked against it: "
    f"{RECOMMENDED_NEXT}"
)

# read_offer prices equal payments from the first month, so a correction made through it would drop
# the offer's balloon or grace period.
AWAITING_STRUCTURE_CORRECTION = (
    "it has a balloon or a grace period, so it is corrected only after the person answers its card "
    "on the screen: on a yes the offer is saved, and the correction goes to save_offer with "
    "replaces; on a no it leaves the check, and the person describes the corrected offer again"
)

# Before any option, a term the person decides, by a ceiling or by a number, is shown on a closed
# term card and saved, so the person goes on to the offer they received.
_TERM_CARD_SAVED = (
    "The screen showed the term card for {term_months} months and saved it as the check's term. "
    "Call ask_offer with no lender, no tracks and no max_term_months in this turn, and write "
    "nothing beside the card or the form"
)

# The rule recommend applies, as the recommendation's result names it to the model.
_RULE_TEXT = (
    "the rule: the cheapest in total of the options whose highest monthly payment in today's "
    "calculation fits the ceiling, of all of them without a ceiling, else the lowest such payment"
)

# The card's sentence on why the preferred option is recommended, one per case of the rule. The
# payment it names is today's calculation's; the card shows the worst past period beside it.
CHEAPEST_IN_TOTAL = "המסלול הזול ביותר בסך הכול"
WHY_CHEAPEST = f"{CHEAPEST_IN_TOTAL} מבין המסלולים שנבדקו."
_WHY_CHEAPEST_FITTING = (
    f"{CHEAPEST_IN_TOTAL} מבין המסלולים שההחזר החודשי שלהם לא עולה על ההחזר המרבי שקבעת."
)
_WHY_ONE_FITS = "המסלול היחיד שההחזר החודשי שלו לא עולה על ההחזר המרבי שקבעת."
_WHY_NONE_FITS = (
    "באף מסלול ההחזר החודשי לא נשאר בתוך ההחזר המרבי שקבעת; במסלול הזה הוא הנמוך ביותר."
)
WHY_ONLY = "זו ההצעה היחידה שנבדקה עד עכשיו."
_WHY_ONLY_FITS = "ההחזר החודשי שלה לא עולה על ההחזר המרבי שקבעת."
_WHY_ONLY_ABOVE = "ההחזר החודשי שלה עולה על ההחזר המרבי שקבעת."
_WHY_CHOSEN = 'בחרת במסלול הזה: "{words}".'
_WHY_END_SUM = "בסוף התקופה משלמים גם תשלום אחד של {balloon_due}."

# One option alone has nothing to be ranked against, so the card evaluates it and shows its price.
_ONLY_OPTION = (
    "this is the check's only option, so the card evaluates it and does not rank it: present it "
    "as the only offer so far and never call it preferred or recommended (no מועדף, מומלץ or "
    "המלצה), and suggest getting another offer to compare it with"
)
# The card already shows this preferred option, so a message presenting it again says nothing
# new; the person still has to read that what they changed was weighed against it.
PREFERRED_UNCHANGED = (
    "the card already recommended this preferred option before this change: write no "
    "recommendation message, only one sentence that says the recommendation stays and how what "
    "is new stands against it: a new offer by how it compares with the preferred option, a new "
    "ceiling by the recommendation fitting it. Never only that the offer was saved"
)
# The term card that follows answers the change, so the reply only confirms the change itself.
_PREFERRED_UNCHANGED_WITH_CARD = (
    "the card already recommended this preferred option before this change, and a term card "
    "follows your reply: write no recommendation message and nothing on the recommendation "
    "standing or fitting, only one sentence confirming the change the person made, such as the "
    "new ceiling"
)
_PERSON_DECIDES = (
    "Change neither the amount nor the term until the person chooses; when they keep them, the "
    "recommendation stands and the remedy is not offered again."
)


_EXAMPLES_REFUSED = (
    "this check holds a real offer, so examples are no longer saved: the check compares real "
    "offers; tell the person so in one line"
)


# What every answer from refinance_at_average rests on, so the model never states a difference
# as a saving the person would keep whole: the fee of repaying early comes off it.
_REFINANCE_BASIS = (
    "each difference is the total paid over the track's months left at its rate today minus "
    "the same at the average rate, or up to the rate change where a track's row says so, an "
    "estimate and not a bank's offer, before the early repayment fee and any other cost of "
    "refinancing; a linked track's totals include the CPI's rise as assumed today"
)
# The same for a folder planned from a bank's offer, which nobody has taken yet.
_OFFER_BASIS = (
    "each difference is the total paid over the track's term at the bank's offered rate minus "
    "the same at the average rate, an estimate from the averages and not another bank's offer; "
    "a linked track's totals include the CPI's rise as assumed today"
)
# What an answer about a bank's offer ends with, so the person leaves with what to ask for.
_OFFER_REQUEST = (
    "after the figures, suggest asking {lender} for a lower rate on each track above the "
    "average, naming each such track and its average rate; name no track that is not above it"
)
# How a refinancing answer in words ends, so the person only confirms to see the table.
_REFINANCE_OFFER = (
    "answer in two or three sentences, then ask whether to show this comparison as a table: "
    "call ask with choices 'כן' and 'לא', and those sentences as its lead_in, since a question "
    "with no answer before it leaves the person with no figure; on a yes, or when the person "
    "asks for a table, call refinance_at_average again with table true"
)
_TRACK_FIGURES: Mapping[TrackFigure, Callable[[Option], Decimal]] = {
    "balance": lambda held: shekels(held.principal),
    "months_left": lambda held: Decimal(_single_term(held)),
    "first_payment": lambda held: shekels(held.summary.first_payment),
    "total_paid": lambda held: shekels(held.summary.total_paid),
}
_COMPARISONS: Mapping[Comparison, Callable[[Decimal, Decimal], bool]] = {
    ">": operator.gt,
    ">=": operator.ge,
    "<": operator.lt,
    "<=": operator.le,
}


@dataclass(frozen=True)
class TrackCondition:
    """A limit on one figure of a folder's track, as the tracks line of the state message
    writes the figure: the amounts in whole shekels, months_left in months. value is the amount
    as the model passes it, a decimal string."""

    field: TrackFigure
    op: Comparison
    value: str

    def test(self) -> Callable[[Option], bool]:
        """The check of whether a track's figure is within the limit; raises ToolError when
        value is no number."""
        limit = decimal_argument("where.value", self.value)
        figure, compare = _TRACK_FIGURES[self.field], _COMPARISONS[self.op]
        return lambda held: compare(figure(held), limit)


@dataclass(frozen=True)
class _Quote:
    """What a lender quoted for an offer described in words; lender is None until named."""

    lender: str | None
    amount: Decimal
    term_months: int | None
    stated_rate: Decimal | None
    monthly_payment: Decimal | None
    type_words: tuple[TypeWord, ...]


@dataclass(frozen=True)
class DroppedOffer:
    """An offer that leaves the check, saved or awaiting its lender, as its lender quoted it."""

    id: str
    lender: str
    amount: Decimal
    term_months: int
    max_term_months: int | None
    grace_months: int | None
    """The grace period that reaches the check's term; None when the lender's no is the reason."""


@dataclass(frozen=True)
class TermChange:
    """What a saved term did to the check's real offers of another term."""

    repriced: list[str]
    """The ids of the offers priced again at the term."""
    awaiting: list[str]
    """The ids of the offers moved out of the options to await their lenders."""
    dropped: list[DroppedOffer]


@dataclass(frozen=True)
class _ShorterTerm:
    """A term shorter than the preferred option's own (from_term_months) at which the option
    fits the ceiling or passes it by a near miss: its first payment, its highest monthly payment
    in today's calculation, by how much that passes the ceiling (None when it fits) and the total
    it saves, all but the first payment in whole shekels."""

    term_months: int
    from_term_months: int
    first_payment: Decimal
    peak_payment: Decimal
    above: Decimal | None
    saving: Decimal


@dataclass(frozen=True)
class PricedOptions:
    """Options ready to be saved, with every price already taken and every refusal behind, so
    saving them calls no engine but for the first term of a loan's check."""

    priced: Sequence[tuple[Option, Simulation]]
    replaced: Sequence[Option]
    """The saved offers they correct, which leave the check."""
    source: OptionSource
    keeps_held: bool
    """An option of the same terms and figures the check already holds is kept in place of the new
    one: the model does not choose the examples, and a confirmed reading may amount to an offer
    already saved. A new offer like a held one is refused before it gets here."""
    first_term: int | None
    """The term a check with none takes from its first offer; None where it had one when the
    options were priced, and for the person's existing loan."""
    # Key: option id. Value: the amount its lender quoted, where the option may borrow another.
    quoted: Mapping[str, Decimal] = field(default_factory=dict)


@dataclass(frozen=True)
class PricedReading:
    """A reading of an offer ready to be saved, and the awaiting offer it settles, if any."""

    reading: Reading
    options: PricedOptions
    awaiting_id: str | None


@dataclass(frozen=True)
class ToolDeps:
    checks: CheckRepository
    options: OptionRepository
    awaiting: AwaitingOfferRepository
    recommendations: RecommendationRepository
    rolling_recommendations: RollingRecommendationRepository
    taken: TakenLoanRepository
    plans: MortgagePlanRepository
    finances: FinancesRepository
    engine: LoanEngine
    sink: EventSink
    transaction: Transaction
    """Keeps what a save writes through the repositories and the sink together."""
    clock: Callable[[], datetime]
    new_id: Callable[[], str]


class OfferTools(ABC):
    """What the tools do with the offers and examples of one loan: price them, save them, read
    those described in words, and settle the ones that await their lenders. CheckTools works on
    the loan of a check, and PartTools of rolling_tools on one part of a rolling check.

    A method belongs here only when it holds for both: one that sets the amount, the term or the
    ceiling, or recommends, belongs to the class of the check. _check, _options, _awaiting_offers
    and _answered_offer give the loan the offers are for and those that compete for it, the whole
    check's here; a subclass states what else its loan decides through the abstract members."""

    _figure_missing_step: str
    """What the model does about an offer in words that states no figure."""
    _interest_only: bool
    """Whether an offer in words is read as a balloon on the whole loan, whose months pay the
    interest alone; as equal payments otherwise."""
    _unread_structures: str
    """The structures no reading has, as a refusal names them to the model."""

    def __init__(self, user_id: str, check_id: str, deps: ToolDeps) -> None:
        self._user_id = user_id
        self._check_id = check_id
        self._deps = deps

    async def _require_not_taken(self, tool: str) -> None:
        """Refuses a change to a check whose person confirmed the loan they took: its loan, term
        and offers stay as the comparison left them."""
        taken = await self._deps.taken.of_check(self._check_id)
        if taken is not None and taken.confirmed:
            raise ToolError(
                f"{tool}: the person reported the loan they took on this check, from "
                f"{taken.lender}, so its loan, term and offers no longer change. Tell them so in "
                "one sentence: if the loan was not taken, the link on the loan's card returns the "
                "check to comparing its offers; otherwise a new check compares new offers"
            )

    async def _priced_at_amount(
        self, offer: Option, loan: LoanRequest
    ) -> tuple[Mapping[str, object], Simulation]:
        """The saved offer's track at the new loan amount, and the engine's price of it."""
        (track,) = cast(list[Mapping[str, object]], offer.loan["tracks"])
        (priced,) = _as_the_checks_loan([{"tracks": [_at_amount(track, loan.amount)]}], loan)
        try:
            return priced, await self._deps.engine.simulate(priced)
        except EngineError as error:
            raise ToolError(
                f"The engine refused the saved offer {offer.id} at the amount {loan.amount}: "
                f"{error}; nothing was saved, and the check keeps its loan. Tell the person and "
                "ask for the correct amount"
            ) from None

    async def _awaiting_of(self, offer: Option, quoted: Decimal | None = None) -> AwaitingOffer:
        """The real offer as one awaiting its lender's answer on a larger loan amount or another
        term, under the same id: its one reading is the track it was saved with, at the amount
        and term the lender quoted, so a yes saves that track at the check's and a no drops it.
        quoted is the amount the lender quoted when the offer borrows another; the offer is then
        priced at it. The engine gives the reading's total rate and the prime it adds up from,
        which the card shows; neither depends on how the loan is repaid, so the engine is asked
        about equal payments whatever the track's method."""
        loan = _require_loan(await self._check(), "the offer").loan
        if quoted is not None and quoted != offer.principal:
            at_quote, price = await self._priced_at_amount(offer, replace(loan, amount=quoted))
            offer = replace(offer, loan=at_quote, summary=price.figures)
        (track,) = cast(list[Mapping[str, object]], offer.loan["tracks"])
        prime = track["rate_kind"] == "prime"
        kind: ReadingKind = (
            "prime_margin" if prime else "fixed_linked" if track["cpi_linked"] else "fixed_unlinked"
        )
        rate = Decimal(str(track["prime_spread" if prime else "annual_rate"]))
        term_months = cast(int, track["term_months"])
        try:
            priced = await self._deps.engine.offer_readings(
                offer.principal,
                term_months,
                rate,
                None,
                prime_total=False,
                mortgage=loan.mortgage,
                interest_only=False,
            )
        except EngineError as error:
            raise ToolError(f"The engine refused the saved offer {offer.id}: {error}") from None
        (engine_reading,) = [r for r in priced.readings if r.kind == kind]
        assert offer.lender is not None, "a real offer always names its lender"
        reading = Reading(
            kind=kind,
            track=track,
            first_payment=offer.summary.lasting_payment,
            total_rate=engine_reading.total_rate,
            approximate=False,
        )
        return AwaitingOffer(
            id=offer.id,
            check_id=self._check_id,
            lender=offer.lender,
            amount=offer.principal,
            term_months=term_months,
            max_term_months=offer.max_term_months,
            stated_rate=rate,
            monthly_payment=None,
            payment_rate=None,
            type_words=(),
            readings=(reading,),
            likely=kind,
            prime=priced.prime,
            rate_as_of=priced.rate_as_of,
            created_at=self._deps.clock(),
        )

    async def _waiting_past_term(self, term_months: int) -> list[DroppedOffer]:
        """The awaiting offers whose grace period reaches term_months, which no term change
        keeps."""
        return [
            _dropped_awaiting(offer, grace)
            for offer in await self._awaiting_offers()
            if (grace := _longest_grace(offer)) >= term_months
        ]

    async def _tell_dropped(
        self, options: Sequence[DroppedOffer], waiting: Sequence[DroppedOffer], term_months: int
    ) -> None:
        """Tells the page of the offers a grace period took out of the check: options, already
        removed, and waiting, removed here from the awaiting offers."""
        for offer in waiting:
            await self._deps.awaiting.remove(self._check_id, offer.id)
        for left in [*options, *waiting]:
            await self._emit_dropped(left, term_months)

    async def _save_repriced(
        self, option: Option, simulation: Simulation, quoted: Decimal | None = None
    ) -> None:
        """Saves the option, whose loan is the one simulation priced, in its own place; quoted is
        _emit_saved's."""
        priced = replace(option, summary=simulation.figures)
        await self._deps.options.replace(priced)
        await self._emit_saved(priced, simulation, quoted)

    async def _emit_saved(
        self, option: Option, simulation: Simulation, quoted: Decimal | None
    ) -> None:
        """Tells the page of a saved option. The event names the amount its lender quoted, given
        as quoted, only where the option borrows another."""
        data = {**_option_data(option), "result": simulation.structured}
        if quoted is not None and quoted != option.principal:
            data["quoted_amount"] = str(quoted)
        await self._deps.sink.emit(self._check_id, OPTION_SAVED, data)

    async def _remove_offers(self, option_ids: Sequence[str], *, withdraw: bool) -> None:
        """Takes saved offers out of the options. The recommendation is withdrawn when withdraw
        says the check changed under it, or when it names one of the offers."""
        withdrawn = await self._withdraw_recommendation(option_ids, changed=withdraw)
        if option_ids:
            await self._deps.options.remove(self._check_id, option_ids)
        if withdrawn or option_ids:
            await self._deps.sink.emit(
                self._check_id,
                OPTIONS_REMOVED,
                {"option_ids": option_ids, "recommendation_removed": withdrawn},
            )

    async def _await_lenders(self, awaiting: Sequence[AwaitingOffer]) -> None:
        """Holds offers taken out of the options for their lenders' answers, each as the awaiting
        offer _awaiting_of made of it."""
        for held in awaiting:
            await self._deps.awaiting.save(held)
            await self._deps.sink.emit(
                self._check_id, OFFER_AWAITING, {**_awaiting_data(held), "identified": True}
            )

    async def save_offer(
        self,
        tracks: Sequence[Mapping[str, object]],
        lender: str | None = None,
        offer_date: str | None = None,
        max_term_months: int | None = None,
        replaces: Sequence[str] = (),
    ) -> str:
        """Saves each track a lender offered as an option of its own, for the whole loan amount:
        the tracks of an offer are alternatives the person chooses between, and the engine
        prices a loan of one track. replaces names the saved offers the tracks correct, which
        leave the check as the tracks are saved; a correction of the existing loan stays it.
        With max_term_months the offer leaves its term open, so code decides the term: one for all
        the tracks, since the options of a check are compared at one term. It is the longest
        _offer_term gives any track but a balloon on the whole loan, or any when all are such
        balloons. A track that states another term than that one or the maximum is refused."""
        if not tracks:
            raise ToolError("tracks is empty; list every track the offer names")
        check = _require_loan(await self._check(), "save_offer")
        tracks = await self._with_margins(tracks)
        as_quoted = tracks
        tracks = [self._taken_track(track, check.loan.amount) for track in tracks]
        for index, track in enumerate(tracks):
            # The term is decided before the engine prices a track, and it differs for a whole
            # balloon, so the end sum the model may leave out is required here.
            if track["method"] == "balloon" and "balloon_amount" not in track:
                raise ToolError(
                    f"tracks[{index}]: balloon_amount must be above 0 when method is 'balloon'; "
                    "correct it and call save_offer again"
                )
        if max_term_months is not None:
            tracks = [{**track, "term_months": max_term_months} for track in tracks]
        for later, track in enumerate(tracks):
            for earlier in range(later):
                if tracks[earlier] == track:
                    raise ToolError(
                        f"tracks[{later}] repeats tracks[{earlier}]; list each track once"
                    )
        if max_term_months is not None:
            # A longer term lowers no payment of a whole balloon, so it follows the term the
            # tracks beside it need and sets one only when it has none beside it.
            whole = [whole_balloon(track) for track in tracks]
            term = max(
                [
                    await self._offer_term(check, track, max_term_months, f"tracks[{index}]: ")
                    for index, track in enumerate(tracks)
                    if all(whole) or not whole[index]
                ]
            )
            for index, stated in enumerate(cast(int, track["term_months"]) for track in as_quoted):
                if stated not in (max_term_months, term):
                    # Without max_term_months the term is saved as the lender's fixed one, which
                    # holds only below the maximum and while no confirmed term rules it out.
                    way_out = (
                        f" If the person chose {stated} themselves, omit max_term_months to save "
                        "it at that term"
                        if check.term_months is None and stated < max_term_months
                        else ""
                    )
                    raise ToolError(
                        f"tracks[{index}]: this offer allows up to {max_term_months} months and "
                        f"the term to save is {term}, not {stated}; pass {max_term_months} as "
                        f"term_months and the save decides the term.{way_out}"
                    )
            tracks = [{**track, "term_months": term} for track in tracks]
        loans = [{"tracks": [track]} for track in tracks]
        offered = await self._priced_options(
            loans, "offer", lender, offer_date, max_term_months, replaces=replaces
        )
        # An offer whose longest term is below the check's was priced at that longest term, and one
        # quoted for less than the loan, where _takes_principal admits it, at its own amount.
        # Neither is an option of the check: it waits for its lender's answer on the check's loan.
        options = [option for option, _ in offered.priced]
        quoted = {
            option.id: principal_of({"tracks": [track]})
            for option, track in zip(options, as_quoted, strict=True)
        }
        covering = [
            option
            for option in options
            if option.principal == check.loan.amount and option.for_term(check.term_months)
        ]
        uncovering = [option for option in options if option not in covering]
        awaiting = [await self._awaiting_of(option, quoted[option.id]) for option in uncovering]
        await self._write_offer(replace(offered, quoted=quoted), awaiting)
        if not covering:
            return READING_ON_SCREEN
        saved = await self._saved_figures(covering)
        # Key: option id. Value: what the model reads of its track.
        told: dict[object, str] = {
            **{
                option.id: f"awaits its lender as {option.id}. {READING_ON_SCREEN}"
                for option in uncovering
            },
            **{option["option_id"]: _inline(option) for option in saved},
        }
        lines: dict[str, object] = {
            f"track {number}": told[option.id] for number, option in enumerate(options, start=1)
        }
        return summary({**lines, "next_step": RECOMMENDED_NEXT})

    async def _with_margins(
        self, tracks: Sequence[Mapping[str, object]]
    ) -> Sequence[Mapping[str, object]]:
        """The tracks, each prime track a lender stated as its whole rate today (prime_rate_today)
        given the margin over today's prime that makes that rate. A lender names either figure,
        and a track is priced by its margin alone."""
        if not any("prime_rate_today" in track for track in tracks):
            return tracks
        prime = (await self._deps.engine.market_series(1)).prime[-1].value
        with_margins: list[Mapping[str, object]] = []
        for index, track in enumerate(tracks):
            if "prime_rate_today" not in track:
                with_margins.append(track)
                continue
            if track["rate_kind"] != "prime" or "prime_spread" in track:
                raise ToolError(
                    f"tracks[{index}]: prime_rate_today is the whole rate of a prime track whose "
                    "margin the lender did not state; pass it alone, with rate_kind 'prime', or "
                    "omit it"
                )
            today = decimal_argument("prime_rate_today", track["prime_rate_today"])
            stated = {key: value for key, value in track.items() if key != "prime_rate_today"}
            with_margins.append({**stated, "prime_spread": str(today - prime)})
        return with_margins

    async def _write_offer(self, offered: PricedOptions, awaiting: Sequence[AwaitingOffer]) -> None:
        """Saves an offer's tracks, and holds those among them that wait on their lender, each as
        the awaiting offer given."""
        await self._write_options(offered)
        if awaiting:
            await self._remove_offers([offer.id for offer in awaiting], withdraw=False)
            await self._await_lenders(awaiting)

    async def save_form_offer(
        self,
        lender: str,
        tracks: Sequence[Mapping[str, object]],
        max_term_months: int,
        method: str,
        grace_months: int,
    ) -> tuple[dict[str, object], str]:
        """Puts the fields of the page's form as the save_offer arguments of the same offer typed
        in words, and saves it there, where everything about the offer is decided. Each track is
        rate_kind, rate (the annual percent of a fixed track, the margin over prime of a prime one)
        and cpi_linked. The form names no amount, so each borrows the check's loan amount, a balloon
        being the whole of it. Returns the arguments and the result save_offer gave, for the
        model's conversation to record as its own call."""
        amount = _require_loan(await self._check(), "save_offer").loan.amount
        structure: dict[str, object] = {"method": method}
        if method == "balloon":
            structure["balloon_amount"] = str(amount)
        if grace_months > 0:
            structure["grace_months"] = grace_months
        loan_tracks = [
            {
                "principal": str(amount),
                "term_months": max_term_months,
                "rate_kind": track["rate_kind"],
                ("prime_spread" if track["rate_kind"] == "prime" else "annual_rate"): track["rate"],
                "cpi_linked": track["cpi_linked"],
                **structure,
            }
            for track in tracks
        ]
        result = await self.save_offer(loan_tracks, lender, max_term_months=max_term_months)
        arguments: dict[str, object] = {
            "tracks": loan_tracks,
            "lender": lender,
            "max_term_months": max_term_months,
        }
        return arguments, result

    async def read_offer(
        self,
        lender: str | None,
        amount: object | None,
        term_months: int | None,
        stated_rate: object | None,
        monthly_payment: object | None,
        type_words: Sequence[TypeWord],
        awaiting_id: str | None,
    ) -> str:
        """Reads an offer described in words back as the loan it means. With awaiting_id it
        starts from that awaiting offer: an argument given replaces its value and the type words
        add to its own. The readings are priced on the amount and term the lender quoted, since
        the payment belongs to them; a saved offer borrows the check's loan amount. Everything is
        checked before anything is saved. An awaiting offer repaid as no reading is, such as one
        with a grace period, is refused."""
        check = _require_loan(await self._check(), "read_offer")
        await self._require_not_taken("read_offer")
        loan = check.loan
        stored = None if awaiting_id is None else await self.awaiting_offer(awaiting_id)
        if stored is not None and not self._reads_again(stored):
            raise ToolError(
                f"awaiting offer {stored.id} is not read again: {AWAITING_STRUCTURE_CORRECTION}"
            )
        base = (
            _Quote(None, loan.amount, check.term_months, None, None, ())
            if stored is None
            else _quote_of(stored)
        )
        quote = _Quote(
            base.lender if lender is None else lender,
            base.amount if amount is None else decimal_argument("amount", amount),
            base.term_months if term_months is None else term_months,
            (
                base.stated_rate
                if stated_rate is None
                else decimal_argument("stated_rate", stated_rate)
            ),
            (
                base.monthly_payment
                if monthly_payment is None
                else decimal_argument("monthly_payment", monthly_payment)
            ),
            tuple(dict.fromkeys([*base.type_words, *type_words])),
        )
        require_named_lender(quote.lender)
        if quote.lender is None:
            raise ToolError(
                "lender is missing; ask the person who made the offer, then call read_offer again"
            )
        if quote.term_months is None:
            raise ToolError(
                "the offer's term is unknown and the check has none; ask the person for the "
                "number of months, then call read_offer again"
            )
        if quote.stated_rate is None and quote.monthly_payment is None:
            raise ToolError(
                "the offer states neither a number nor a monthly payment, so nothing can be read "
                f"back; {self._figure_missing_step}"
            )
        if stored is None:
            await self._refuse_awaiting_again(quote)
        try:
            priced = await self._deps.engine.offer_readings(
                quote.amount,
                quote.term_months,
                quote.stated_rate,
                quote.monthly_payment,
                prime_total="prime" in quote.type_words,
                mortgage=loan.mortgage,
                interest_only=self._interest_only,
            )
        except EngineError as error:
            raise ToolError(
                f"The engine refused the offer: {error}; correct it and call read_offer again"
            ) from None
        decision = decide(priced, quote.stated_rate, quote.monthly_payment, quote.type_words)
        if decision.outcome == "unrecognized":
            await self._deps.sink.emit(self._check_id, OFFER_UNRECOGNIZED, {"lender": quote.lender})
            return READING_ON_SCREEN
        # The analyzer compares single loans of the check's amount and term, and a lender who
        # quoted less, or another term, may not lend that, so such an offer waits for the
        # lender's answer even when identified.
        max_term_months = None if stored is None else stored.max_term_months
        covers = quote_covers(
            quote.amount, quote.term_months, max_term_months, loan.amount, check.term_months
        )
        if decision.outcome == "awaiting" or not covers:
            offer = AwaitingOffer(
                id=self._deps.new_id() if stored is None else stored.id,
                check_id=self._check_id,
                lender=quote.lender,
                amount=quote.amount,
                term_months=quote.term_months,
                max_term_months=max_term_months,
                stated_rate=quote.stated_rate,
                monthly_payment=quote.monthly_payment,
                payment_rate=priced.payment_rate,
                type_words=quote.type_words,
                readings=decision.readings,
                likely=decision.likely,
                prime=priced.prime,
                rate_as_of=priced.rate_as_of,
                created_at=self._deps.clock() if stored is None else stored.created_at,
            )
            await self._write_awaiting(offer, identified=decision.outcome == "identified")
            return READING_ON_SCREEN
        (reading,) = decision.readings
        assert quote.monthly_payment is not None, "only a quoted payment identifies an offer"
        priced_reading = await self._priced_reading(
            reading,
            quote.lender,
            quote.term_months if check.term_months is None else check.term_months,
            max_term_months,
            None if stored is None else stored.id,
        )
        saved = await self._write_readings([priced_reading])
        await self._deps.sink.emit(
            self._check_id,
            OFFER_IDENTIFIED,
            {
                "option_id": saved["option_id"],
                "lender": quote.lender,
                "reading": reading.to_json(),
                "prime": str(priced.prime),
                "rate_as_of": priced.rate_as_of.isoformat(),
                "monthly_payment": str(quote.monthly_payment),
                "quoted_amount": str(quote.amount),
                "loan_amount": str(loan.amount),
            },
        )
        return summary(
            {
                **saved,
                "next_step": "the person's screen shows how the offer was identified, so do not "
                f"repeat it; {RECOMMENDED_NEXT}",
            }
        )

    async def _write_awaiting(self, offer: AwaitingOffer, *, identified: bool) -> None:
        """Holds an offer read from words for its answer, removing the check's examples."""
        await self._deps.awaiting.save(offer)
        await self._remove_examples(await self._options())
        await self._deps.sink.emit(
            self._check_id, OFFER_AWAITING, {**_awaiting_data(offer), "identified": identified}
        )

    async def confirm_reading(self, awaiting_id: str, kind: ReadingKind) -> None:
        """Saves the reading the person chose on an awaiting offer's card as the offer; an offer
        whose quote does not cover the check is refused, since it is saved only through its
        lender's answer. AwaitingOfferNotFoundError propagates for an offer the check does not
        hold."""
        offer = await self._answered_offer(awaiting_id)
        check = _require_loan(await self._check(), "the offer")
        loan = check.loan
        if not offer.covers(loan.amount, check.term_months):
            raise ToolError(
                f"awaiting offer {awaiting_id} is quoted for {_quoted(offer)}, and the check is "
                f"for {_asked(loan.amount, check.term_months)}; answer its lender's question "
                "instead"
            )
        reading = _held_reading(offer, kind)
        await self._write_readings([await self._priced_reading(*_saved_as(reading, offer, check))])

    async def answer_amount(self, awaiting_id: str, covers: bool, kind: ReadingKind | None) -> str:
        """The lender's answer to an offer whose quote does not cover the check, less than its
        loan or another term than its own: covers saves its reading, the chosen kind or the only
        one it holds, as an offer of the loan amount for the check's term on the same terms;
        otherwise the offer leaves the check. Every reading is priced before anything is saved, so
        an engine refusal leaves them all waiting. The answer is the lender's for its whole offer,
        so it settles the same way every other track of that offer still awaiting it: an awaiting
        offer of the same lender, quoted amount and term with its one reading known.
        AwaitingOfferNotFoundError propagates for an offer the check does not hold."""
        offer = await self._answered_offer(awaiting_id)
        check = _require_loan(await self._check(), "the offer")
        loan = check.loan
        if offer.covers(loan.amount, check.term_months):
            correction = (
                "a later detail of it goes to read_offer with its awaiting_id"
                if self._reads_again(offer)
                else AWAITING_STRUCTURE_CORRECTION
            )
            raise ToolError(
                f"awaiting offer {awaiting_id} is quoted for {_quoted(offer)}, which covers the "
                f"check's {_asked(loan.amount, check.term_months)}, so it has no question for "
                f"its lender; {correction}"
            )
        tracks = [
            held
            for held in await self._awaiting_offers()
            if held.id != offer.id
            and held.lender == offer.lender
            and held.amount == offer.amount
            and held.term_months == offer.term_months
            and held.max_term_months == offer.max_term_months
            and len(held.readings) == 1
        ]
        if not covers:
            await self._write_declined([offer, *tracks], check.term_months)
            return DROPPED_ON_SCREEN
        if kind is None:
            if len(offer.readings) > 1:
                held = ", ".join(reading.kind for reading in offer.readings)
                raise ToolError(
                    f"awaiting offer {awaiting_id} still leaves its type open between {held}; "
                    "pass the reading the person said the lender meant, or ask them"
                )
            (reading,) = offer.readings
        else:
            reading = _held_reading(offer, kind)
        answered = [(reading, offer), *((track.readings[0], track) for track in tracks)]
        saved = await self._write_readings(
            [await self._priced_reading(*_saved_as(each, held, check)) for each, held in answered]
        )
        return summary({**saved, "next_step": RECOMMENDED_NEXT})

    async def _write_declined(
        self, declined: Sequence[AwaitingOffer], term_months: int | None
    ) -> None:
        """Takes the offers their lender declined out of the check, whose term is term_months."""
        for offer in declined:
            await self._deps.awaiting.remove(self._check_id, offer.id)
            await self._emit_dropped(_dropped_awaiting(offer, None), term_months)

    async def _emit_dropped(self, dropped: DroppedOffer, term_months: int | None) -> None:
        """Tells the page that the offer left the check, whose term is term_months. The grace
        period is in the event only when it is the reason."""
        loan = _require_loan(await self._check(), "the offer").loan
        data: dict[str, object] = {
            "awaiting_id": dropped.id,
            "lender": dropped.lender,
            "quoted_amount": str(dropped.amount),
            "loan_amount": str(loan.amount),
            "quoted_term_months": dropped.term_months,
            "max_term_months": dropped.max_term_months,
            "term_months": term_months,
        }
        if dropped.grace_months is not None:
            data["grace_months"] = dropped.grace_months
        await self._deps.sink.emit(self._check_id, OFFER_DROPPED, data)

    async def awaiting_offer(self, awaiting_id: str) -> AwaitingOffer:
        """The awaiting offer the model names; the refusal of an id the check does not hold says
        which ones it holds, since an offer the person answered on the screen no longer awaits:
        it is a saved option or left the check."""
        try:
            return await self._deps.awaiting.get(self._check_id, awaiting_id)
        except AwaitingOfferNotFoundError:
            held = [offer.id for offer in await self._deps.awaiting.list(self._check_id)]
            raise ToolError(
                f"this check holds no awaiting offer {awaiting_id!r}; the offers awaiting their "
                f"lenders are: {', '.join(held) if held else 'none'}. An offer the person answered "
                "on the screen no longer awaits: it is among the saved options, or it left the "
                "check. A new offer the person describes goes to read_offer without awaiting_id, "
                f"or to save_offer when it has {self._unread_structures}"
            ) from None

    async def _refuse_awaiting_offer(
        self,
        track: Mapping[str, object],
        lender: str | None,
        check: LoanCheck,
        amount: Decimal,
        where: str,
    ) -> None:
        """Refuses saving, as an offer of the check, the track of an offer that awaits its
        lender's answer on the check's loan amount and term: only the lender's yes saves it. A
        save is always at the check's amount and term, so the track is told by its rate."""
        for offer in await self._awaiting_offers():
            if offer.covers(amount, check.term_months) or not _same_lender(offer.lender, lender):
                continue
            if any(_same_rate(reading.track, track) for reading in offer.readings):
                raise ToolError(
                    f"{where}this is {offer.lender}'s offer of {_quoted(offer)}, awaiting "
                    f"{offer.id}: the person's screen asks whether the lender lends "
                    f"{_asked(amount, check.term_months)} on the same terms. Save it only through "
                    "answer_offer_amount, once the person tells the lender's answer"
                )

    async def _refuse_awaiting_again(self, quote: _Quote) -> None:
        """Refuses a new offer equal to an awaiting one in all it quotes but its type words,
        which a later message about the same offer adds."""
        wordless = replace(quote, type_words=())
        for offer in await self._awaiting_offers():
            if replace(_quote_of(offer), type_words=()) == wordless:
                correction = (
                    f"to change it, call read_offer with awaiting_id {offer.id}"
                    if self._reads_again(offer)
                    else AWAITING_STRUCTURE_CORRECTION
                )
                raise ToolError(
                    f"this offer is already awaiting its lender as {offer.id}; {correction}"
                )

    async def _priced_reading(
        self,
        reading: Reading,
        lender: str,
        term_months: int,
        max_term_months: int | None,
        awaiting_id: str | None,
    ) -> PricedReading:
        """The reading's track as a real offer of the check's loan amount at term_months, the
        check's term once it has one, with the longest term its lender allows; the offer of an
        awaiting one keeps its id."""
        amount = _require_loan(await self._check(), "the offer").loan.amount
        track = {**_at_amount(reading.track, amount), "term_months": term_months}
        options = await self._priced_options(
            [{"tracks": [track]}],
            "offer",
            lender,
            None,
            max_term_months,
            confirmed_reading=True,
            option_id=awaiting_id,
        )
        return PricedReading(reading, options, awaiting_id)

    async def _write_readings(self, readings: Sequence[PricedReading]) -> dict[str, object]:
        """Saves each reading as a real offer, removing the check's examples, and settles the
        awaiting offer it answers. Returns the first one's figures, before the others are saved."""
        figures: list[dict[str, object]] = []
        for priced in readings:
            options = await self._write_options(priced.options)
            if not figures:
                figures = await self._saved_figures(options)
            if priced.awaiting_id is not None:
                await self._settle(priced.awaiting_id, priced.reading)
        (first,) = figures
        return first

    async def _settle(self, awaiting_id: str, reading: Reading) -> None:
        await self._deps.awaiting.remove(self._check_id, awaiting_id)
        await self._deps.sink.emit(
            self._check_id,
            OFFER_SETTLED,
            {"awaiting_id": awaiting_id, "kind": reading.kind, "reading": reading.to_json()},
        )

    async def _priced_options(
        self,
        loans: Sequence[Mapping[str, object]],
        source: OptionSource,
        lender: str | None,
        offer_date: str | None,
        max_term_months: int | None,
        *,
        confirmed_reading: bool = False,
        option_id: str | None = None,
        replaces: Sequence[str] = (),
        existing: bool = False,
        simulations: Sequence[Simulation] = (),
    ) -> PricedOptions:
        """The loans as options ready to be saved. Nothing is written, so a refusal of one loan
        saves none of them. replaces names the saved offers the loans correct. Each loan is
        refused when it borrows other than the check's loan amount, when an offer is the track of
        one awaiting its lender's answer on the loan amount (unless confirmed_reading says the save
        is a reading the person or the lender confirmed), when an offer of a fixed term is not at
        the check's term, and, for an offer that is no confirmed reading, when an option of the same
        terms and figures is already saved. option_id names the one loan's option when it continues
        an offer the check knew by that id, so the model's id for an offer holds through its waits;
        new options get new ids. existing marks the options as the person's existing loan, as does
        replacing it, the correction taking its change month when it states none; the existing loan
        is one track, so its correction is one loan replacing it alone.
        simulations, when given, are the loans' prices taken before the call, one per loan: they
        replace the pricing alone, and every other refusal above still applies."""
        assert option_id is None or len(loans) == 1, "an id names one option"
        assert not simulations or len(simulations) == len(loans), "one price per loan"
        tool = "save_offer" if source == "offer" else "save_examples"
        await self._require_not_taken(tool)
        require_named_lender(lender)
        offered = None if offer_date is None else _offer_date(offer_date)
        check = _require_loan(await self._check(), tool)
        requested = check.loan
        replaced = _replaced_offers(await self._deps.options.list(self._check_id), replaces)
        corrected = [option for option in replaced if option.existing]
        if len(corrected) > 1:
            raise ToolError(
                f"replaces names {', '.join(option.id for option in corrected)}, each marked as "
                "the person's existing loan; a correction replaces one existing loan, so name "
                "only the one the person corrects"
            )
        if corrected and len(loans) > 1:
            raise ToolError(
                f"replaces names {corrected[0].id}, the person's existing loan, and the existing "
                "loan is one track: pass only its corrected track, and save any other track "
                "with no replaces"
            )
        if corrected:
            (loaded,) = corrected
            existing = True
            loans = [_keeping_rate_change(loan, loaded) for loan in loans]
        kept = [option for option in await self._options() if option not in replaced]
        priced: list[tuple[Option, Simulation]] = []
        for index, loan in enumerate(_as_the_checks_loan(loans, requested)):
            where = f"tracks[{index}]: " if source == "offer" else f"example {index + 1}: "
            try:
                simulation = (
                    simulations[index] if simulations else await self._deps.engine.simulate(loan)
                )
            except EngineError as error:
                remedy = (
                    f"correct it and call {tool} again"
                    if source == "offer"
                    else "no example was saved"
                )
                raise ToolError(f"{where}The engine refused the loan: {error}; {remedy}") from None
            principal = principal_of(loan)
            if not self._takes_principal(principal, requested.amount):
                raise ToolError(
                    f"{where}this loan borrows {principal}, not the check's loan amount of "
                    f"{requested.amount}; save it with a principal of {requested.amount}. If the "
                    "person wants another amount, call set_loan first"
                )
            if source == "offer" and max_term_months is None and check.term_months is not None:
                (track,) = cast(list[Mapping[str, object]], loan["tracks"])
                if track["term_months"] != check.term_months:
                    if grace_months_of(track) >= check.term_months:
                        remedy = (
                            f"This offer has a grace period of {grace_months_of(track)} months: "
                            f"{_GRACE_REACHES_TERM}. Put no question to its lender: tell the "
                            "person why in one sentence, and that a longer term for the check "
                            "lets it be compared"
                        )
                    elif not self._reads(track):
                        remedy = (
                            "This offer has a balloon or a grace period: ask the person whether "
                            f"the lender gives it for {check.term_months} months, and save it "
                            f"with term_months {check.term_months} only on a yes"
                        )
                    else:
                        remedy = (
                            "An offer its lender quoted for another term goes to read_offer with "
                            "that term, and waits for the lender's answer on the check's term"
                        )
                    raise ToolError(
                        f"{where}this offer runs for {track['term_months']} months and the check "
                        f"is for {check.term_months}: options of different terms are never "
                        f"compared. {remedy}"
                    )
            option = Option(
                id=self._deps.new_id() if option_id is None else option_id,
                check_id=self._check_id,
                loan=loan,
                source=source,
                lender=lender,
                offer_date=offered,
                max_term_months=max_term_months,
                summary=simulation.figures,
                created_at=self._deps.clock(),
                existing=existing,
            )
            if source == "offer" and not confirmed_reading:
                (track,) = cast(list[Mapping[str, object]], loan["tracks"])
                await self._refuse_awaiting_offer(track, lender, check, requested.amount, where)
            same = next((other for other in kept if _same_option(other, option)), None)
            if same is not None and source == "offer" and not confirmed_reading:
                raise ToolError(
                    f"{where}this option is already saved as option {same.id}, with the "
                    "same figures; use that option rather than saving it again"
                )
            priced.append((option, simulation))
        first_term: int | None = None
        if source == "offer" and not existing and check.term_months is None:
            terms = sorted({cast(int, term) for option, _ in priced for term in _terms(option)})
            if len(terms) > 1:
                raise ToolError(
                    f"the tracks run for {' and '.join(map(str, terms))} months, and a check "
                    "compares offers of one term, which its first offer sets; nothing was saved. "
                    "Ask the person which term to compare, then save the tracks of that term alone"
                )
            (first_term,) = terms
        return PricedOptions(
            priced,
            replaced,
            source,
            keeps_held=source == "example" or confirmed_reading,
            first_term=first_term,
        )

    async def _write_options(self, options: PricedOptions) -> list[Option]:
        """Saves the options and returns them as the check holds them, with a held option in place
        of a new one where keeps_held says so. The offers they replace leave the check first, with
        a recommendation that names one, and an offer removes the examples."""
        if options.replaced:
            await self._remove_options([option.id for option in options.replaced], OPTIONS_REMOVED)
        kept = await self._options()
        held = []
        for option, simulation in options.priced:
            if options.keeps_held:
                same = next((other for other in kept if _same_option(other, option)), None)
                if same is not None:
                    held.append(same)
                    continue
            held.append(option)
            await self._deps.options.add(option)
            await self._emit_saved(option, simulation, options.quoted.get(option.id))
        if options.source == "offer":
            await self._remove_examples(kept)
        return held

    async def _saved_figures(self, options: Sequence[Option]) -> list[dict[str, object]]:
        """Each saved option's id, figures and comparisons with the options of its term, an
        example's after its track."""
        every = await self._options()
        saved = []
        for option in options:
            figures = {
                **({"track": track_text(option)} if option.source == "example" else {}),
                "option_id": option.id,
                **_money_figures(option),
                "price": price_text(option),
            }
            comparisons = [
                _comparison(option, other)
                for other in every
                if other.id != option.id and _terms(other) == _terms(option)
            ]
            if comparisons:
                figures["compared"] = "; ".join(comparisons)
            saved.append(figures)
        return saved

    async def _remove_examples(self, options: Iterable[Option]) -> None:
        """A real offer replaces the check's examples: they leave its options, and a
        recommendation that names one leaves with them, so no comparison, recommendation or
        remedy measures an offer against an example."""
        removed = [option.id for option in options if option.source == "example"]
        if removed:
            await self._remove_options(removed, EXAMPLES_REMOVED)

    async def _remove_options(self, removed: Sequence[str], event: str) -> None:
        """Removes the options from the check, and its recommendation when it names one of
        them, then tells the page under the event given. The recommendation goes first, so a
        failure between the two never leaves it naming a removed option."""
        withdrawn = await self._withdraw_recommendation(removed, changed=False)
        await self._deps.options.remove(self._check_id, removed)
        await self._deps.sink.emit(
            self._check_id,
            event,
            {"option_ids": list(removed), "recommendation_removed": withdrawn},
        )

    async def _offer_term(
        self,
        check: LoanCheck,
        track: Mapping[str, object],
        max_term_months: int,
        where: str,
    ) -> int:
        """A track of an offer that leaves the term open is priced at the check's confirmed term, or
        at the offer's maximum when that is shorter. Before a term is confirmed it takes the term
        the engine's search over the track gives: without a ceiling the shortest whose first
        payment is under the target, with one the shortest that fits it, else the longest. A
        balloon on the whole loan pays the same each month at any term, so it takes its longest
        with no search. The track given runs for max_term_months; where names it in a
        refusal."""
        if check.term_months is not None:
            return min(check.term_months, max_term_months)
        ceiling = check.payment_ceiling
        if whole_balloon(track):
            return max_term_months
        (loan,) = _as_the_checks_loan([{"tracks": [track]}], check.loan)
        (longest,) = cast(list[Mapping[str, object]], loan["tracks"])
        engine = self._deps.engine
        try:
            if ceiling is None:
                proposed = await engine.propose_offer_term(longest, FIRST_PAYMENT_TARGET)
                term = proposed.term_months
            elif ceiling == 0:
                # No term fits a zero ceiling, and the engine's search takes a positive one.
                term = max_term_months
            else:
                term = (await engine.offer_term(longest, ceiling)).term_months
        except EngineError as error:
            raise ToolError(
                f"{where}The engine refused the offer: {error}; correct it and call save_offer "
                "again"
            ) from None
        return term

    async def _recommendable(self, check: LoanCheck, loan: LoanRequest) -> list[Option]:
        """The options a recommendation may name: of the check's loan amount and term."""
        return [
            option
            for option in await self._options()
            if option.principal == loan.amount and option.for_term(check.term_months)
        ]

    async def _check(self) -> Check:
        return await self._deps.checks.get(self._user_id, self._check_id)

    async def _options(self) -> list[Option]:
        return await self._deps.options.list(self._check_id)

    async def _awaiting_offers(self) -> list[AwaitingOffer]:
        return await self._deps.awaiting.list(self._check_id)

    async def _answered_offer(self, awaiting_id: str) -> AwaitingOffer:
        """The awaiting offer the person or its lender answers."""
        return await self._deps.awaiting.get(self._check_id, awaiting_id)

    def _reads_again(self, offer: AwaitingOffer) -> bool:
        """Whether read_offer may take a later detail of the awaiting offer."""
        return all(self._reads(reading.track) for reading in offer.readings)

    @abstractmethod
    def _reads(self, track: Mapping[str, object]) -> bool:
        """Whether read_offer reads an offer as repaid the way the track is."""

    @abstractmethod
    def _taken_track(self, track: Mapping[str, object], amount: Decimal) -> Mapping[str, object]:
        """An offer's track as it is priced on a loan of amount."""

    @abstractmethod
    def _takes_principal(self, principal: Decimal, loan_amount: Decimal) -> bool:
        """Whether an option that borrows principal may be saved on a loan of loan_amount."""

    @abstractmethod
    async def _withdraw_recommendation(self, removed: Sequence[str], *, changed: bool) -> bool:
        """Removes the recommendation that rests on the options about to be removed, or on what
        changed says the check changed. Returns whether it did."""


class CheckTools(OfferTools):
    """The tools of one person's check, and the saves code makes on it without a model call.

    Each method checks its arguments, writes through the ports of ToolDeps and emits the page's
    events; a refusal raises ToolError, whose message the model reads as the call's result."""

    async def set_loan(
        self,
        purpose: str | None,
        amount: object,
        payment_ceiling: object | None = None,
        *,
        mortgage: bool | None = None,
    ) -> str:
        """Saves the loan, and the payment ceiling as stated when the person named one with it,
        so a ceiling in the message that states the loan is saved before the term card proposes
        a term. Everything is checked before anything is saved, and a mortgage folder refuses
        every loan. A goal is saved trimmed, and one longer than PURPOSE_MAX_LENGTH is refused.
        mortgage is given by the opening card alone; left out, the loan stays what
        the check holds, a consumer loan when it holds none.

        A recommendation and an option hold for the loan amount they were made for, so a new
        amount withdraws the recommendation of another and removes every option of another:
        the examples, which save_examples makes anew; a real offer of a smaller amount, which
        waits on its lender's answer on the new amount, as read_offer keeps an offer quoted for
        less; and one of a larger amount, saved again at the new amount, as read_offer saves an
        offer quoted for more. The person's existing loan is saved again at any new amount, since
        no lender is asked: the new amount corrects a misread figure. Every offer saved again is
        priced before anything is written, so an engine refusal leaves the check as it was."""
        check = _require_borrowing(await self._check())
        await self._require_not_taken("set_loan")
        purpose = goal_argument(purpose)
        current = check.loan if isinstance(check, LoanCheck) else None
        if mortgage is None:
            mortgage = current is not None and current.mortgage
        try:
            loan = LoanRequest(purpose, decimal_argument("amount", amount), mortgage)
        except LoanError as error:
            raise ToolError(f"{error}; ask the person for the correct amount") from None
        ceiling = None if payment_ceiling is None else ceiling_argument(payment_ceiling)
        await self._require_priced(loan)
        others = [option for option in await self._options() if option.principal != loan.amount]
        moved = [option for option in others if option.source == "offer"]
        awaiting = [
            await self._awaiting_of(offer)
            for offer in moved
            if offer.principal < loan.amount and not offer.existing
        ]
        repriced = [
            (offer, *await self._priced_at_amount(offer, loan))
            for offer in moved
            if offer.existing or offer.principal > loan.amount
        ]
        await self._deps.checks.set_loan(self._check_id, loan)
        data = _json_ready(asdict(loan))
        await self._deps.sink.emit(self._check_id, LOAN_SET, data)
        if ceiling is not None:
            data = {**data, **await self.save_stated_ceiling(ceiling)}
        recommendation = await self._deps.recommendations.latest(self._check_id)
        withdrawn = recommendation is not None and recommendation.loan_amount != loan.amount
        if not withdrawn and not others:
            return summary(data)
        if withdrawn:
            await self._deps.recommendations.remove(self._check_id)
        removed = [option.id for option in others]
        await self._deps.options.remove(self._check_id, removed)
        await self._deps.sink.emit(
            self._check_id,
            OPTIONS_REMOVED,
            {"option_ids": removed, "recommendation_removed": withdrawn},
        )
        await self._await_lenders(awaiting)
        for offer, priced, simulation in repriced:
            await self._write_options(
                await self._priced_options(
                    [priced],
                    "offer",
                    offer.lender,
                    None if offer.offer_date is None else offer.offer_date.isoformat(),
                    offer.max_term_months,
                    option_id=offer.id,
                    existing=offer.existing,
                    simulations=[simulation],
                )
            )
        if awaiting:
            next_step = _OFFERS_AWAIT_THE_AMOUNT
        elif repriced:
            next_step = _REPRICED
        elif others:
            next_step = _EXAMPLES_OF_THE_AMOUNT
        else:
            next_step = _RECOMMEND_FOR_THE_AMOUNT
        return summary({**data, "next_step": next_step})

    async def _require_priced(self, loan: LoanRequest) -> None:
        """The engine alone knows the principal limits it prices; asking it for the example
        tracks of the amount refuses an amount outside them, naming the limit."""
        try:
            await self._deps.engine.suggest(loan.amount, MAX_TERM, mortgage=loan.mortgage)
        except EngineError as error:
            raise ToolError(
                f"The engine refused the amount: {error}; tell the person the range this "
                "analyzer prices and ask for an amount within it"
            ) from None

    async def ask_term(self, term_months: int | None) -> str:
        """With term_months None, the card proposes a term; with a number, the card shows that
        term's first payment. The question's basis tells the card where the term comes from: the
        assumption the proposed term rests on, the shorter term the recommendation suggested,
        with what it saves, or a term the person typed."""
        check = _require_loan(await self._check(), "ask_term")
        loan = check.loan
        if term_months is not None:
            _require_term(term_months, loan)
            if term_months == await self._last_card_term():
                raise ToolError(
                    f"The last term card already showed {term_months} months, so the person's "
                    f"answer confirms it: call set_term with {term_months}"
                )
        if term_months is None:
            proposed, basis = await self._proposed_term(check, loan)
        else:
            proposed, basis = await self._explicit_term(check, loan, term_months)
        await self._show_term_card(loan, proposed, basis)
        return ASKED_RESULT

    async def ask_prime_average(self, written: str | None) -> str:
        """Puts on an admin's screen the form that takes the average margin on mortgage prime
        tracks and its month, starting at the margin the admin wrote, else the one the engine
        holds, and at the held month, with the latest month the engine records one for. Only
        the form's own request records a figure, once the admin saves it, so the model's
        reading of the message is a starting value the admin sees before it counts."""
        market = await self._deps.engine.market_series(1)
        held = market.mortgage_prime_margin
        if written is not None:
            margin: str | None = written
        else:
            margin = None if held is None else str(held.margin)
        question: dict[str, object] = {
            "kind": "prime_average",
            "margin": margin,
            "month": None if held is None else held.month.isoformat(),
            "latest_month": market.rate_as_of.replace(day=1).isoformat(),
        }
        await self._deps.sink.emit(
            self._check_id, QUESTION_ASKED, {"question": question, "lead_in": None}
        )
        return ASKED_RESULT

    async def confirm_term_for_ceiling(self) -> int:
        """Shows the term card the check's ceiling decides and saves its term, so a ceiling the
        person names settles the term without a second confirmation. Returns the term."""
        check = _require_loan(await self._check(), "a term for the ceiling")
        loan = check.loan
        assert check.payment_ceiling is not None, "a term for the ceiling needs a ceiling"
        proposed, basis = await self._proposed_term(check, loan)
        await self._show_term_card(loan, proposed, basis)
        await self.save_term(proposed.term_months)
        return proposed.term_months

    async def show_typed_term(self) -> bool:
        """Shows the closed card of the check's saved term when the person typed it on the term
        card rather than confirming the card's own term, so they see its first payment and, on a
        check with no ceiling, that none is set. Returns whether it did."""
        check = _require_loan(await self._check(), "a typed term's card")
        loan = check.loan
        assert check.term_months is not None, "a confirmed term is saved before its line"
        if check.term_months == await self._last_card_term():
            return False
        await self._show_term_card(loan, *await self._explicit_term(check, loan, check.term_months))
        return True

    async def _settle_named_term(self, check: LoanCheck, term_months: int) -> bool:
        """Shows the closed term card of a term the person names after confirming one, on a check
        that holds no option yet, so they see its first payment with no second confirmation.
        Returns whether it did."""
        if check.term_months is None or await holds_option(self._deps, self._check_id):
            return False
        await self._show_term_card(
            check.loan, *await self._explicit_term(check, check.loan, term_months)
        )
        return True

    async def _show_term_card(
        self, loan: LoanRequest, proposed: ProposedTerm, basis: Mapping[str, object]
    ) -> None:
        """Puts the term card for the proposed term and its basis on the person's screen. A card
        priced on the lender examples names the market rate it was worked out at, the average on
        consumer loans or on a mortgage's fixed unlinked tracks, so it never reads as an offer;
        the shorter term the recommendation suggests is priced on the recommended option itself,
        so its card names none."""
        question: dict[str, object] = {
            "kind": "term",
            "term_months": proposed.term_months,
            "first_payment": str(proposed.first_payment),
            "basis": basis,
        }
        if basis["kind"] != "shorter":
            market = await self._deps.engine.market_series(1)
            rate, month = (
                (market.mortgage_fixed_rate, market.mortgage_rate_month)
                if loan.mortgage
                else (market.consumer_rate, market.consumer_rate_month)
            )
            question["market"] = {
                "rate": str(rate),
                "month": month.isoformat(),
                "mortgage": loan.mortgage,
            }
        await self._deps.sink.emit(
            self._check_id, QUESTION_ASKED, {"question": question, "lead_in": None}
        )

    async def ask_offer(
        self,
        lender: str | None,
        tracks: Sequence[Mapping[str, object]],
        max_term_months: int | None,
    ) -> str:
        """Shows the offer form with whatever the person already said filled in. The values are
        a starting point for the boxes: the form validates what the person submits, and
        save_offer what the model saves from it. An offer with nothing missing is refused, since
        the form would only ask the person for what they already said. In a rolling check the
        repayment method chosen on the form tells the part the offer is for."""
        check = await self._check()
        if not isinstance(check, RollingCheck):
            _require_loan(check, "ask_offer")
        require_named_lender(lender)
        if (
            lender is not None
            and max_term_months is not None
            and tracks
            and all(track["rate"] is not None for track in tracks)
        ):
            raise ToolError(
                "the offer already names its lender, every track's rate and its term, so the "
                "form has nothing to ask; save it with save_offer and "
                f"max_term_months={max_term_months}, since the offer leaves the term open up to "
                "that"
            )
        question = {
            "kind": "offer",
            "lender": lender,
            "tracks": [dict(track) for track in tracks],
            "max_term_months": max_term_months,
        }
        await self._deps.sink.emit(
            self._check_id, QUESTION_ASKED, {"question": question, "lead_in": None}
        )
        return ASKED_RESULT

    async def compare_terms(self, direction: TermDirection) -> str:
        """Shows the person a card that prices the recommendation's preferred option at its own
        term and at the next terms TERM_STEP months apart in the direction they asked for, each
        with its payment today and in the worst period history holds, so they see what a change
        costs before choosing one there. A shorter term whose payment today passes the ceiling by
        more than a near miss is left out; a longer one stops at the longest term the option's
        lender allows, and a term within the option's grace period is never priced. A balloon on
        the whole loan gets the card of _compare_balloon_terms instead."""
        check = _require_loan(await self._check(), "compare_terms")
        loan = check.loan
        if check.term_months is None:
            raise ToolError(
                "the check has no term yet; show the term card with ask_term without term_months"
            )
        recommendation = await self._deps.recommendations.latest(self._check_id)
        if recommendation is None:
            raise ToolError(
                "the comparison prices the recommended option, and the check has no "
                "recommendation yet; save the options first, and the recommendation follows them"
            )
        preferred = await self._deps.options.get(self._check_id, recommendation.preferred_option_id)
        (track,) = cast(list[Mapping[str, object]], preferred.loan["tracks"])
        if whole_balloon(track):
            return await self._compare_balloon_terms(check, preferred, track, direction)
        if preferred.source == "offer" and preferred.max_term_months is None:
            raise ToolError(
                "the recommended offer's lender fixed its term, so no other term can be priced; "
                "tell the person in one line and suggest asking the lender for another term"
            )
        current = cast(int, track["term_months"])
        longest = max_term(loan) if preferred.max_term_months is None else preferred.max_term_months
        ceiling = check.payment_ceiling
        steps = _compared_terms(current, direction, longest)
        if not steps:
            raise ToolError(_no_other_term(direction, current, longest))
        grace = grace_months_of(track)
        terms = [term for term in steps if term > grace]
        if not terms:
            raise ToolError(
                f"the offer's grace period of {grace} months leaves no shorter term to price; "
                "tell the person in one line"
            )
        rows = [_term_row(current, preferred.summary)]
        for term in terms:
            figures = await self._figures_at(track, term)
            # A shorter term only raises the payment, so the terms after this one are above too.
            if (
                direction == "shorter"
                and ceiling is not None
                and figures.peak_payment > _near_miss_limit(ceiling)
            ):
                break
            rows.append(_term_row(term, figures))
        if len(rows) == 1:
            raise ToolError(_all_above_ceiling(ceiling, terms[0]))
        return await self._show_terms_card(check, preferred, direction, {"rows": rows})

    async def _compare_balloon_terms(
        self,
        check: LoanCheck,
        preferred: Option,
        track: Mapping[str, object],
        direction: TermDirection,
    ) -> str:
        """The terms card of a recommended balloon on the whole loan: a row per whole year up to
        the longest term its lender allows, or the check's longest when the lender named none, and
        a row for its current term. The monthly payment is no reason to prefer a term, so each row
        states the interest paid over it and the sum due at its end, in either direction, and no
        row is left out for the ceiling. The card's balloon field holds the current term and
        whether the payment can change: prime or the CPI moves it, or a fixed rate changes on a
        set date."""
        current = cast(int, track["term_months"])
        longest = max_term(check.loan)
        if preferred.max_term_months is not None:
            longest = min(longest, preferred.max_term_months)
        years = range(_BALLOON_TERM_STEP, longest + 1, _BALLOON_TERM_STEP)
        terms = sorted({*years, current})
        if terms == [current]:
            raise ToolError(
                f"the option runs for {current} months, and there is no other whole year up to "
                f"{longest} months to compare; tell the person in one line"
            )
        rows = []
        for term in terms:
            figures = preferred.summary if term == current else await self._figures_at(track, term)
            assert figures.balloon_due is not None, "a balloon track has a sum due at its end"
            rows.append(
                {
                    **_term_row(term, figures),
                    "interest": str(interest_total(track, figures.total_paid, term)),
                    "balloon_due": str(figures.balloon_due),
                }
            )
        balloon = {
            "current_term_months": current,
            "payment_changes": track["rate_kind"] == "prime"
            or track["cpi_linked"]
            or "rate_changes_after_months" in track,
        }
        compared = {"balloon": balloon, "rows": rows}
        return await self._show_terms_card(check, preferred, direction, compared)

    async def _show_terms_card(
        self,
        check: LoanCheck,
        preferred: Option,
        direction: TermDirection,
        compared: Mapping[str, object],
    ) -> str:
        """Puts the terms card of the preferred option on the person's screen; compared holds its
        rows, and the balloon field of a balloon on the whole loan."""
        question = {
            "kind": "terms",
            "direction": direction,
            "lender": preferred.lender,
            "source": preferred.source,
            "payment_ceiling": _json_value(check.payment_ceiling),
            **compared,
        }
        await self._deps.sink.emit(
            self._check_id, QUESTION_ASKED, {"question": question, "lead_in": None}
        )
        return ASKED_RESULT

    async def _figures_at(self, track: Mapping[str, object], term_months: int) -> OptionFigures:
        """The figures of a terms card's option at another term."""
        priced = {"tracks": [{**track, "term_months": term_months}]}
        try:
            return (await self._deps.engine.simulate(priced)).figures
        except EngineError as error:
            raise ToolError(
                f"The engine refused to price the option at {term_months} months: {error}"
            ) from None

    async def _explicit_term(
        self, check: LoanCheck, loan: LoanRequest, term_months: int
    ) -> tuple[ProposedTerm, dict[str, object]]:
        """The card of an explicit term with its basis: the shorter term the check's
        recommendation suggests when the term is that one, priced on the recommended option so
        the card states what it saves and any excess over the ceiling; otherwise a typed term,
        priced on the lender examples."""
        shorter = await self._suggested_shorter_term(check)
        if shorter is not None and shorter.term_months == term_months:
            basis: dict[str, object] = {
                "kind": "shorter",
                "amount": str(check.payment_ceiling),
                "from_term_months": shorter.from_term_months,
                # The key stored term cards already carry for this payment.
                "worst_payment": str(shorter.peak_payment),
                "above": _json_value(shorter.above),
                "saving": str(shorter.saving),
            }
            return ProposedTerm(term_months, shorter.first_payment), basis
        first_payment = await self._first_payment(loan, term_months)
        basis = {"kind": "typed", "ceiling_set": check.payment_ceiling is not None}
        return ProposedTerm(term_months, first_payment), basis

    async def suggested_shorter_term(self) -> int | None:
        """The shorter term _shorter_term finds for the check's recommended option; None without
        one, a ceiling or a recommendation."""
        check = await self._check()
        if not isinstance(check, LoanCheck):
            return None
        shorter = await self._suggested_shorter_term(check)
        return None if shorter is None else shorter.term_months

    async def longer_terms_due(self) -> tuple[str | None, int] | None:
        """The lender and term of the recommended offer when its highest payment today passes
        the check's ceiling and it fits at a longer term its lender allows, one the terms card in
        the longer direction prices; None otherwise."""
        check = await self._check()
        recommendation = await self._deps.recommendations.latest(self._check_id)
        # Only a loan's check holds a recommendation.
        if not isinstance(check, LoanCheck):
            return None
        if check.payment_ceiling is None or recommendation is None:
            return None
        preferred = await self._deps.options.get(self._check_id, recommendation.preferred_option_id)
        ceiling = check.payment_ceiling
        if _fits(preferred, ceiling) or not await self._fits_on_terms_card(preferred, ceiling):
            return None
        return preferred.lender, _single_term(preferred)

    async def _fits_on_terms_card(self, option: Option, ceiling: Decimal) -> bool:
        """Whether the option is a real offer whose lender left its term open, and one of the
        longer terms the terms card prices for it fits the ceiling. A longer term never lowers the
        payment of a balloon on the whole loan."""
        if option.source != "offer" or option.max_term_months is None or ceiling == 0:
            return False
        (track,) = cast(list[Mapping[str, object]], option.loan["tracks"])
        if whole_balloon(track):
            return False
        longest = {**track, "term_months": option.max_term_months}
        found = await self._deps.engine.offer_term(longest, ceiling)
        compared = _compared_terms(_single_term(option), "longer", option.max_term_months)
        return found.comfortable and any(term >= found.term_months for term in compared)

    async def _suggested_shorter_term(self, check: LoanCheck) -> _ShorterTerm | None:
        ceiling = check.payment_ceiling
        recommendation = await self._deps.recommendations.latest(self._check_id)
        if ceiling is None or recommendation is None:
            return None
        preferred = await self._deps.options.get(self._check_id, recommendation.preferred_option_id)
        return await self._shorter_term(preferred, ceiling)

    async def _last_card_term(self) -> int | None:
        """The term of the check's latest question when it is a term card."""
        asked = await self._deps.sink.latest(self._check_id, QUESTION_ASKED)
        if asked is None:
            return None
        question = cast(Mapping[str, object], asked["question"])
        return cast(int, question["term_months"]) if question.get("kind") == "term" else None

    async def _proposed_term(
        self, check: LoanCheck, loan: LoanRequest
    ) -> tuple[ProposedTerm, dict[str, object]]:
        """The proposed term with the basis the card states for it: the shortest term at which
        every lender example's highest payment today fits the check's ceiling, or the longest
        term when none does. Without a ceiling, the payment the card assumes stands in for one
        and is searched the same way, so typing that payment as the ceiling confirms the same
        term."""
        known = check.payment_ceiling
        ceiling = FIRST_PAYMENT_TARGET if known is None else known
        found = await self._comfortable_term(loan, ceiling, any_track=False)
        term = max_term(loan) if found is None else found
        proposed = ProposedTerm(term, await self._first_payment(loan, term))
        if known is None:
            return proposed, _term_basis("first_payment_target", ceiling, found is not None)
        return proposed, _term_basis("ceiling", ceiling, found is not None)

    async def _first_payment(self, loan: LoanRequest, term_months: int) -> Decimal:
        """The higher first payment of the lender examples, as the engine's term proposal gives."""
        examples = await self._lender_examples(loan, term_months)
        return max(figures.lasting_payment for _, figures in examples)

    async def _lender_examples(
        self, loan: LoanRequest, term_months: int
    ) -> list[tuple[Mapping[str, object], OptionFigures]]:
        """The engine's unlinked example tracks of the loan at the term, each with its simulated
        figures. They are what most lenders offer, so the engine's term and loan searches use
        them alone; the linked example is priced at the check's term."""
        engine = self._deps.engine
        examples = []
        for track in await engine.suggest(loan.amount, term_months, mortgage=loan.mortgage):
            if not track["cpi_linked"]:
                simulation = await engine.simulate({"tracks": [track]})
                examples.append((track, simulation.figures))
        return examples

    async def set_term(self, term_months: int) -> str:
        check = _require_loan(await self._check(), "set_term")
        _require_term(term_months, check.loan)
        settled = await self._settle_named_term(check, term_months)
        try:
            change = await self.save_term(term_months)
        except EngineError as error:
            raise ToolError(
                f"The engine refused to price the offers at {term_months} months: {error}"
            ) from None
        data: dict[str, object] = {"term_months": term_months}
        if change.repriced:
            data["offers_repriced"] = ", ".join(change.repriced)
        if change.awaiting:
            data["offers_awaiting"] = f"{', '.join(change.awaiting)}: {OFFERS_AWAIT_THE_TERM}"
        if change.dropped:
            data["offers_dropped"] = dropped_text(
                change.dropped, term_months, back="at a longer term"
            )
        if settled:
            data["next_step"] = _TERM_CARD_SAVED.format(term_months=term_months)
        return summary(data)

    async def save_term(self, term_months: int) -> TermChange:
        """Saves the term and brings every real offer to it, so each option on the card is for the
        term the person is deciding on. An offer whose lender allows the term is priced again at
        it. An offer whose grace period reaches the term, saved or awaiting its lender, leaves the
        check: no month would repay the loan, so there is nothing to ask its lender. Any other
        offer (a fixed term that is not this one, a maximum below it) leaves the options and waits
        for its lender's answer on the term, as an offer quoted for less than the loan waits on the
        amount. The person's existing loan is priced again at any term, since no lender is asked:
        the new term corrects the months left they read, and the engine refuses one its grace
        period reaches. All the prices are taken before anything is written, so an engine refusal
        saves nothing. The page's term confirmation saves through here too. A recommendation is
        made for a term, so a new term withdraws it."""
        check = _require_loan(await self._check(), "set_term")
        await self._require_not_taken("set_term")
        _require_term(term_months, check.loan)
        repriced = []
        awaiting = []
        dropped = []
        for option in await self._options():
            if option.source != "offer" or option.for_term(term_months):
                continue
            (track,) = cast(list[Mapping[str, object]], option.loan["tracks"])
            longest = option.max_term_months
            if not option.existing and grace_months_of(track) >= term_months:
                dropped.append(dropped_option(option, track))
            elif option.existing or (longest is not None and term_months <= longest):
                loan = {**option.loan, "tracks": [{**track, "term_months": term_months}]}
                repriced.append((option, loan, await self._deps.engine.simulate(loan)))
            else:
                awaiting.append(await self._awaiting_of(option))
        dropped_waiting = await self._waiting_past_term(term_months)
        await self._deps.checks.set_term(self._check_id, term_months)
        await self._deps.sink.emit(self._check_id, TERM_SET, {"term_months": term_months})
        await self._remove_offers(
            [*(offer.id for offer in awaiting), *(offer.id for offer in dropped)],
            withdraw=check.term_months != term_months,
        )
        await self._await_lenders(awaiting)
        await self._tell_dropped(dropped, dropped_waiting, term_months)
        for option, loan, simulation in repriced:
            await self._save_repriced(replace(option, loan=loan), simulation)
        return TermChange(
            repriced=[option.id for option, _, _ in repriced],
            awaiting=[offer.id for offer in awaiting],
            dropped=[*dropped, *dropped_waiting],
        )

    async def set_ceiling(self, amount: object) -> str:
        """The ceiling the person states replaces any ceiling the check held."""
        return await self._with_recheck(await self.save_stated_ceiling(ceiling_argument(amount)))

    async def save_stated_ceiling(self, ceiling: Decimal) -> dict[str, str]:
        await self._deps.checks.set_ceiling(self._check_id, ceiling, "stated")
        data = {"payment_ceiling": str(ceiling), "ceiling_source": "stated"}
        await self._deps.sink.emit(self._check_id, CEILING_SET, data)
        return data

    async def _with_recheck(self, data: Mapping[str, object]) -> str:
        """The summary, telling the model what a ceiling change calls for in the same turn: to
        recommend again when the check holds a recommendation, or, when it holds no option yet
        and its term is confirmed or its term card is the open question, the offer form, once the
        term the ceiling decides is shown and saved."""
        if await self._deps.recommendations.latest(self._check_id) is not None:
            return summary({**data, "next_step": _RECHECK_THE_RECOMMENDATION})
        check = await self._check()
        confirmed = isinstance(check, LoanCheck) and check.term_months is not None
        term_asked = confirmed or await self._last_card_term() is not None
        if term_asked and not await holds_option(self._deps, self._check_id):
            term_months = await self.confirm_term_for_ceiling()
            next_step = _TERM_CARD_SAVED.format(term_months=term_months)
            return summary({**data, "next_step": next_step})
        return summary(data)

    async def update_finances(self, **fields: object) -> str:
        data, finances = await self.save_told_finances(fields)
        if finances.missing():
            return summary(data)
        return await self._with_recheck(data)

    async def save_told_finances(
        self, fields: Mapping[str, object]
    ) -> tuple[dict[str, object], Finances]:
        """Saves the figures the person told, and the check's ceiling, which they derive once none
        is missing. Returns what the model reads of them, and the finances."""
        try:
            check, finances = await save_finances(self._check_id, self._user_id, fields, self._deps)
        except FinancesError as error:
            raise ToolError(f"{error}; correct it and call update_finances again") from None
        except EngineError as error:
            raise ToolError(
                f"The engine refused the finances: {error}; nothing was saved, so correct them "
                "and call update_finances again"
            ) from None
        data = {
            **finances_figures(finances),
            "payment_ceiling": check.payment_ceiling,
            "ceiling_source": check.ceiling_source,
        }
        return data, finances

    async def save_examples(self) -> str:
        """Saves every example track the engine suggests for the check's loan amount and term, in
        one step and all or none, so the check never holds part of the set and the model cannot
        leave one out. An example the check already holds is kept in place of saving it again.
        Once the check holds a real offer of its loan amount, or an offer awaiting its lender, an
        example illustrates nothing the person is deciding, so they are refused."""
        check = _require_loan(await self._check(), "save_examples")
        loan = check.loan
        amount = loan.amount
        if check.term_months is None:
            raise ToolError(
                "the check has no term yet, and the examples are priced for its term; show the "
                "term card with ask_term and save the examples once the person confirms it"
            )
        if (
            any(
                option.source == "offer" and option.principal == amount
                for option in await self._options()
            )
            or await self._awaiting_offers()
        ):
            raise ToolError(_EXAMPLES_REFUSED)
        try:
            tracks = await self._deps.engine.suggest(
                amount, check.term_months, mortgage=loan.mortgage
            )
        except EngineError as error:
            raise ToolError(
                f"The engine refused to suggest the examples: {error}; no example was saved"
            ) from None
        loans = [{"tracks": [track]} for track in tracks]
        priced = await self._priced_options(loans, "example", None, None, None)
        saved = await self._saved_figures(await self._write_options(priced))
        return summary(
            {f"example {number}": _inline(option) for number, option in enumerate(saved, start=1)}
        )

    async def answer_offer_amount(
        self, awaiting_id: str, covers: bool, kind: ReadingKind | None
    ) -> str:
        """answer_amount for the model, whose unknown awaiting id is a refusal it can act on."""
        await self.awaiting_offer(awaiting_id)
        return await self.answer_amount(awaiting_id, covers, kind)

    async def _write_options(self, options: PricedOptions) -> list[Option]:
        """On a check with no term, the term of a lender's offer becomes the check's confirmed
        term, since the offer form prices a new offer at it, as the term card would confirm it;
        the person's existing loan confirms none. Tracks of one offer priced together each carry
        that term, and the first one saved confirms it."""
        held = await super()._write_options(options)
        check = _require_loan(await self._check(), "the offer")
        if options.first_term is not None and check.term_months is None:
            await self.save_term(options.first_term)
        return held

    async def _withdraw_recommendation(self, removed: Sequence[str], *, changed: bool) -> bool:
        """Removes the check's recommendation when it names an option about to be removed, or when
        changed says the check changed under it. Returns whether it did."""
        recommendation = await self._deps.recommendations.latest(self._check_id)
        withdrawn = recommendation is not None and (
            changed or any(named in removed for named in recommendation.named_option_ids)
        )
        if withdrawn:
            await self._deps.recommendations.remove(self._check_id)
        return withdrawn

    async def ask(self, question: Mapping[str, object], lead_in: str | None) -> str:
        choices = question["choices"]
        assert choices is None or isinstance(choices, list)
        _require_hebrew("lead_in", lead_in)
        _require_hebrew("text", question["text"])
        for choice in choices or []:
            _require_hebrew("choices", choice)
        check = await self._check()
        if question["offer_clone"] and isinstance(check, RollingCheck):
            raise ToolError("a rolling check is not cloned; do what the person asked in this check")
        if (
            question["offer_clone"]
            and await self._deps.recommendations.latest(self._check_id) is None
        ):
            raise ToolError(
                "offer_clone is for a change to a recommendation this check has; there is none "
                "yet, so do what the person asked in this check"
            )
        field = question["field"]
        if isinstance(check, MortgageFolder) and field in LOAN_FIELDS:
            raise ToolError(FOLDER_HOLDS_NO_LOAN)
        known = _known_fields(check, await self._deps.finances.get(self._user_id))
        if field in known:
            raise ToolError(
                f"{field} is already known: {_summary_value(known[field])}; do not ask for it again"
            )
        await self._deps.sink.emit(
            self._check_id, QUESTION_ASKED, {"question": question, "lead_in": lead_in}
        )
        return ASKED_RESULT

    async def show_scenario(
        self,
        cpi_per_year: str | None,
        prime_per_year: str | None,
        cpi_like_last_years: int | None = None,
        prime_like_last_years: int | None = None,
    ) -> str:
        check = await self._check()
        term_months = check.term_months if isinstance(check, LoanCheck) else None
        # An example of a term the check has left stays saved; the table compares one term.
        options = [option for option in await self._options() if option.for_term(term_months)]
        shown = await self.put_scenario(
            options, cpi_per_year, prime_per_year, cpi_like_last_years, prime_like_last_years
        )
        recommendation = await self._deps.recommendations.latest(self._check_id)
        preferred = None if recommendation is None else recommendation.preferred_option_id
        kind = "example" if shown.cheapest.source == "example" else "offer"
        return (
            f"{shown.where} {shown.leader(preferred)} Reply with one sentence only: that {kind} "
            f"is preferred in this scenario, {SCENARIO_REASON}"
        )

    async def put_scenario(
        self,
        options: Sequence[Option],
        cpi_per_year: str | None,
        prime_per_year: str | None,
        cpi_like_last_years: int | None,
        prime_like_last_years: int | None,
    ) -> "ShownScenario":
        """Prices the options on the scenario and puts their table, or the way to the same table
        shown before, on the person's screen."""
        if not options:
            raise ToolError(
                "the check has no saved option to price on a scenario yet; ask the person for an "
                "offer first"
            )
        given: dict[str, object | None] = {
            "cpi_per_year": cpi_per_year,
            "prime_per_year": prime_per_year,
            "cpi_like_last_years": cpi_like_last_years,
            "prime_like_last_years": prime_like_last_years,
        }
        named = {key: value for key, value in given.items() if value is not None}
        try:
            priced = [
                (
                    option,
                    await self._deps.engine.simulate_scenario(option.loan, named),
                    await self._deps.engine.simulate_scenario(option.loan, {}),
                )
                for option in options
            ]
        except EngineError as error:
            raise ToolError(f"{error}; correct the scenario and call show_scenario again") from None
        chosen = priced[0][1]
        rows = [_scenario_row(option, on, today) for option, on, today in priced]
        title: dict[str, object] = {
            "scenario": {
                "cpi_per_year": str(chosen.cpi_per_year),
                "prime_per_year": str(chosen.prime_per_year),
                "cpi_like_last_years": chosen.cpi_like_last_years,
                "prime_like_last_years": chosen.prime_like_last_years,
            },
            "named": sorted(named),
        }
        # A table of this scenario that still holds these rows is in the conversation, so the
        # page leads to it rather than repeat it.
        earlier = [
            table
            for table in await self._deps.sink.since(self._check_id, SCENARIO_SHOWN, OPTION_SAVED)
            if all(table[key] == value for key, value in title.items())
        ]
        if earlier and earlier[-1]["rows"] == rows:
            await self._deps.sink.emit(self._check_id, SCENARIO_RECALLED, title)
            where = (
                "is already in the conversation with the same figures, and the person's screen "
                "now shows a link to it"
            )
        else:
            await self._deps.sink.emit(self._check_id, SCENARIO_SHOWN, {**title, "rows": rows})
            where = "is on the person's screen under a title naming the scenario"
        return ShownScenario(
            f"The table of every option on the scenario of the CPI rising {chosen.cpi_per_year}% "
            f"a year and prime {chosen.prime_per_year} points a year {where}.",
            priced,
            rows,
        )

    async def schedule_table(self, option_id: str) -> dict[str, object]:
        """The option's naming fields and figures with its schedule table, from its latest
        option.saved event: the rows its total was computed from, not priced again, since a prime
        option's total would move with a later Bank of Israel rate. The offer a confirmed loan
        was taken on answers with that loan's terms, figures and schedule."""
        try:
            option = await self._deps.options.get(self._check_id, option_id)
        except KeyError:
            raise ToolError(f"the check holds no option {option_id}") from None
        taken = await self._deps.taken.of_check(self._check_id)
        if taken is not None and taken.confirmed and taken.offer_id == option_id:
            return {
                **_taken_option_data(taken),
                **schedule_table(
                    replace(option, loan=taken.loan, summary=taken.summary),
                    await self._taken_simulation(taken, "schedule", "its schedule cannot be shown"),
                ),
            }
        simulation = await self._saved_simulation(option_id)
        return {**_option_data(option), **schedule_table(option, simulation)}

    async def _saved_simulation(self, option_id: str) -> Mapping[str, Any]:
        """The engine's simulation the option's figures were saved from, month by month."""
        (saved, *_) = [
            event
            for event in reversed(await self._deps.sink.all_of(self._check_id, OPTION_SAVED))
            if event["option_id"] == option_id
        ]
        return cast(Mapping[str, Any], saved["result"])

    async def show_chart(self, series: str, months: int) -> str:
        if series not in _CHART_SERIES:
            raise ToolError(f"series must be one of {', '.join(_CHART_SERIES)}, not {series!r}")
        try:
            market = await self._deps.engine.market_series(months)
        except EngineError as error:
            raise ToolError(f"{error}; correct the months and call show_chart again") from None
        points: tuple[MarketPoint, ...]
        if series == "prime":
            points, as_of = market.prime, market.rate_as_of
        else:
            points, as_of = market.cpi_change, market.cpi_as_of
        await self._deps.sink.emit(self._check_id, CHART_SHOWN, chart_data(series, points, as_of))
        return (
            f"The {series} chart of {len(points)} months, {points[0].month:%Y-%m} to "
            f"{points[-1].month:%Y-%m}, is on the person's screen under its own title; do not "
            "list its values again"
        )

    async def show_status(self) -> str:
        """Puts on the person's screen where the check stands. The event holds no data: the page
        composes the status from the check's events up to it, words it and names the next step,
        so the model writes nothing beside it."""
        check = await self._check()
        if not isinstance(check, RollingCheck):
            _require_loan(check, "show_status")
        await self._deps.sink.emit(self._check_id, STATUS_SHOWN, {})
        return STATUS_ON_SCREEN

    async def add_mortgage_tracks(
        self,
        tracks: Sequence[Mapping[str, object]],
        pasted: str,
        terms: PlanTerms = HELD_TERMS,
    ) -> str:
        """Creates a mortgage check of the person's for each track of a mortgage they already
        hold, described by the figures the model extracted of pasted, the person's message: the
        loan, the months left as its confirmed term, the track as the lender's offer marked as the
        existing loan, and code's recommendation, all with no model call. Every track's excerpt is
        matched to the lines of pasted before the prime is read, and one that does not match
        refuses the whole call. Every track is priced once, before any check is created; a track
        that cannot be loaded or priced creates no check and is reported with its reason, while
        the others are loaded. Each new check opens with the track's own lines of pasted as the
        person's message, uncounted, so its model can answer about every figure of the statement
        about that track, then track.loaded naming this check as its source; this check records
        mortgage_tracks.added with the checks created and the tracks skipped. A
        check refused while it is built is deleted before that record, which names its track as
        failed, and the remaining tracks are still loaded; any other error is no refusal and goes
        on. Tracks load only in a mortgage folder; any other check refuses the call, and so do
        tracks of a bank other than the folder's (mortgage_lender). The first bank a loaded track
        names becomes the folder's lender. The checks created join the folder's plan, or make
        it with terms, those of a mortgage the person holds unless the plan form gives its
        own. The checks, their events, the lender, the plan and this check's record are one
        save: an error other than a track's refusal keeps none of them."""
        folder = _require_folder(await self._check(), TRACKS_NEED_FOLDER)
        if not 1 <= len(tracks) <= MAX_TRACKS:
            raise ToolError(
                f"tracks holds {len(tracks)} tracks; pass from 1 to {MAX_TRACKS}, and when the "
                "person described more, ask them to send the rest in another message"
            )
        lender = mortgage_lender(tracks, folder.lender)
        excerpts = [
            track_excerpt(_excerpt_of(described), pasted, n)
            for n, described in enumerate(tracks, 1)
        ]
        prime = (await self._deps.engine.market_series(1)).prime[-1].value
        today = self._deps.clock().date()
        read = [
            loaded_track(n, described, excerpt, lender, today, prime)
            for n, (described, excerpt) in enumerate(zip(tracks, excerpts, strict=True), 1)
        ]
        priced: list[tuple[LoadedTrack, Simulation]] = []
        skipped: list[Skipped] = []
        for track in read:
            if isinstance(track, Skipped):
                skipped.append(track)
                continue
            try:
                simulation = await self._deps.engine.simulate({"tracks": [track.track]})
            except EngineError as error:
                skipped.append(Skipped(track.position, track.name, _refused(error), ()))
                continue
            priced.append((track, simulation))
        created: list[tuple[str, LoadedTrack]] = []
        async with self._deps.transaction():
            for track, simulation in priced:
                check_id = self._deps.new_id()
                await self._deps.checks.add(
                    NewCheck(id=check_id, user_id=self._user_id, created_at=self._deps.clock())
                )
                try:
                    await self._load_track(check_id, track, simulation)
                except (ToolError, EngineError):
                    skipped.append(Skipped(track.position, track.name, "failed", ()))
                    # The check was made in this call, so it holds no counted message to keep.
                    await self._deps.checks.delete(check_id, MESSAGE_COUNTED, self._deps.clock())
                    continue
                created.append((check_id, track))
            if created and folder.lender is None and lender is not None:
                await self._deps.checks.set_folder_lender(self._check_id, lender)
            if created:
                await self._deps.plans.load(
                    self._check_id,
                    self._deps.new_id(),
                    terms,
                    self._deps.clock(),
                    [(check_id, track.name) for check_id, track in created],
                )
            await self._record_tracks_added(created, skipped)
        return TRACKS_ON_SCREEN

    async def sum_tracks(self, names: Sequence[str], where: Sequence[TrackCondition] = ()) -> str:
        """The totals of the folder's open tracks the model names that pass every condition of
        where, and of its other open tracks, so an answer about part of the mortgage, or about
        which tracks to repay to reach a payment, rests on comparisons and sums code made.
        Refuses a check that is not a mortgage folder, and a name that is not exactly one open
        track's, listing the open tracks' names."""
        folder = _require_folder(await self._check(), _holds_no_tracks("sum_tracks"))
        tracks = await open_tracks(folder, self._deps)
        _require_open_tracks(names, [name for name, _ in tracks])
        passes = [condition.test() for condition in where]
        chosen = [
            (name, held)
            for name, held in tracks
            if name in names and all(test(held) for test in passes)
        ]
        others = [track for track in tracks if track not in chosen]
        return summary(
            {
                "chosen": ", ".join(name for name, _ in chosen) if chosen else None,
                "chosen_total": tracks_total(held for _, held in chosen) if chosen else None,
                "others": ", ".join(name for name, _ in others) if others else None,
                "others_total": tracks_total(held for _, held in others) if others else None,
            }
        )

    async def refinance_at_average(self, names: Sequence[str], table: bool) -> str:
        """What refinancing the open tracks the model names to the market's average would change
        in the total paid: each named track whose rate the engine called above the average bank
        rate on new tracks of its kind is priced at that average over its months left, and the
        difference in the total is code's, each total rounded to the shekel first, as is the
        first payment of all the folder's open tracks with those tracks at the average. A prime
        track is priced at prime plus the entered average margin. A track whose rate is not
        above the average is named without a price, and so is a track with no figure to
        compare: a prime track while no average margin is entered, and an unlinked track whose
        rate changes, which has no average of its kind. A linked track whose rate changes is
        compared up to the change (_changing_rate_row), and its difference counts in the sum
        beside the others'.

        In a folder planned from a bank's offer, the same figures weigh that offer against the
        averages: the basis says so, and the answer ends with what to ask that bank for.

        With table, the comparison reaches the page as a table, a row per named track and the
        totals, and the model's result holds none of its figures; the same table asked for again
        leads to the latest one. Without it, the model gets the figures and offers the table.
        Refuses a check that is not a mortgage folder, and a name that is not exactly one open
        track's."""
        folder = _require_folder(await self._check(), _holds_no_tracks("refinance_at_average"))
        offer = await self._planned_offer(folder)
        tracks = await open_tracks(folder, self._deps)
        _require_open_tracks(names, [name for name, _ in tracks])
        rows = [await self._refinance_row(name, held) for name, held in tracks if name in names]
        payment = plan_totals(held for _, held in tracks).first_payment
        repriced = [row for row in rows if row["difference"] is not None]
        change = sum((cast(Decimal, row["payment_change"]) for row in repriced), Decimal(0))
        totals = {
            "first_payment": str(shekels(payment)),
            "first_payment_at_average": str(shekels(payment + change)),
            # Each row's difference is of its two rounded totals, so the rows add up to this one.
            "difference": (
                str(sum((Decimal(cast(str, row["difference"])) for row in repriced), Decimal(0)))
                if repriced
                else None
            ),
        }
        basis = _REFINANCE_BASIS if offer is None else _OFFER_BASIS
        if table:
            return await self._show_refinance(rows, totals, basis, offer is not None)
        request = None if offer is None else _OFFER_REQUEST.format(lender=offer["lender"])
        return summary(
            {
                "above_average": "; ".join(map(_refinance_clause, repriced)) or None,
                "difference_total": totals["difference"],
                "mortgage_first_payment": (
                    f"{totals['first_payment']} today, {totals['first_payment_at_average']} "
                    "with those tracks at the average"
                    if repriced
                    else f"{totals['first_payment']} today, and the same at the average"
                ),
                "not_above_average": ", ".join(
                    cast(str, row["name"])
                    for row in rows
                    if row["not_compared"] is None and row["difference"] is None
                )
                or None,
                "not_compared": ", ".join(
                    cast(str, row["name"]) for row in rows if row["not_compared"] is not None
                )
                or None,
                "basis": basis,
                **({} if request is None else {"request": request}),
                "table": _REFINANCE_OFFER,
            }
        )

    async def show_offer_comparison(self) -> None:
        """Draws the comparison of every open track of the folder with the market's averages on
        the page, with no model call: what a folder planned from a bank's offer shows once its
        tracks load."""
        folder = _require_folder(await self._check(), _holds_no_tracks("the comparison"))
        names = [name for name, _ in await open_tracks(folder, self._deps)]
        await self.refinance_at_average(names, table=True)

    async def _refinance_row(self, name: str, held: Option) -> dict[str, object]:
        """One track's row of the refinancing comparison: its rate against the average of its
        kind, and for a track above the average, its first payment and the difference in its
        total at that average. not_compared says why a track has no comparison."""
        (track,) = cast(list[Mapping[str, object]], held.loan["tracks"])
        price = held.summary.price
        assert price is not None, "the engine prices every track it simulates"
        first = shekels(held.summary.first_payment)
        row: dict[str, object] = {
            "name": name,
            "rate_kind": track["rate_kind"],
            "rate_today": str(price.rate_today),
            "average": None,
            "average_month": None,
            "against": None,
            "first_payment": str(first),
            "first_payment_at_average": None,
            "difference": None,
            "not_compared": None,
        }
        if "rate_changes_after_months" in track:
            return await self._changing_rate_row(row, track, held)
        if price.against_market is None:
            return {**row, "not_compared": "no_average"}
        assert price.market_rate_month is not None, "a compared rate has its average"
        assert price.market_rate is not None, "a compared rate has its average"
        row |= {
            "average": str(price.market_rate),
            "average_month": price.market_rate_month.isoformat(),
            "against": price.against_market,
        }
        if price.against_market != "above":
            return row
        replaced = {**track, **_at_average(track, price)}
        at_average = (await self._deps.engine.simulate({"tracks": [replaced]})).figures
        return row | {
            "total_paid": str(shekels(held.summary.total_paid)),
            "total_paid_at_average": str(shekels(at_average.total_paid)),
            "first_payment_at_average": str(shekels(at_average.first_payment)),
            "difference": str(shekels(held.summary.total_paid) - shekels(at_average.total_paid)),
            # To the agora, for the totals, which add exact payments before rounding.
            "payment_change": at_average.first_payment - held.summary.first_payment,
        }

    async def _changing_rate_row(
        self, row: dict[str, object], track: Mapping[str, object], held: Option
    ) -> dict[str, object]:
        """The row of a track whose rate changes on a set date, compared up to that change,
        since no total past it is known. The track is priced again: its stored price may
        predate the average of its kind. Above the average, the difference is of what is paid
        up to the change plus the balance left then, at the track's rate and at the average.
        A track with no average of its kind is named as not compared."""
        today = (await self._deps.engine.simulate({"tracks": [track]})).figures
        price = today.price
        assert price is not None, "the engine prices every track it simulates"
        if price.against_market is None:
            return {**row, "not_compared": "rate_changes"}
        assert price.market_rate_month is not None, "a compared rate has its average"
        assert price.market_rate is not None, "a compared rate has its average"
        row |= {
            "average": str(price.market_rate),
            "average_month": price.market_rate_month.isoformat(),
            "against": price.against_market,
        }
        if price.against_market != "above":
            return row
        replaced = {**track, **_at_average(track, price)}
        at_average = (await self._deps.engine.simulate({"tracks": [replaced]})).figures
        kept, refinanced = today.until_change, at_average.until_change
        assert kept is not None, "a track whose rate changes has figures up to the change"
        assert refinanced is not None, "a track whose rate changes has figures up to the change"
        change_month = _month_after(self._deps.clock().date(), kept.months)
        return row | {
            "first_payment_at_average": str(shekels(at_average.first_payment)),
            "difference": str(
                shekels(kept.paid + kept.balance) - shekels(refinanced.paid + refinanced.balance)
            ),
            "payment_change": at_average.first_payment - held.summary.first_payment,
            "rate_changes_month": change_month.isoformat(),
            "paid_until_change": str(shekels(kept.paid)),
            "paid_until_change_at_average": str(shekels(refinanced.paid)),
            "balance_at_change": str(shekels(kept.balance)),
            "balance_at_change_at_average": str(shekels(refinanced.balance)),
        }

    async def _show_refinance(
        self,
        rows: Sequence[Mapping[str, object]],
        totals: Mapping[str, object],
        basis: str,
        offer: bool,
    ) -> str:
        """Draws the comparison on the page, marked as a bank's offer's in a folder planned from
        one, or leads to the latest table when it holds the same rows and totals, and tells the
        model what to write beside it."""
        table: dict[str, object] = {"rows": [_table_row(row) for row in rows], "totals": totals}
        if offer:
            table["offer"] = True
        shown = await self._deps.sink.all_of(self._check_id, REFINANCE_SHOWN)
        if shown and shown[-1] == table:
            await self._deps.sink.emit(self._check_id, REFINANCE_RECALLED, {})
            where = (
                "is already in the conversation with the same figures, and the person's screen "
                "now shows a link to it"
            )
        else:
            await self._deps.sink.emit(self._check_id, REFINANCE_SHOWN, table)
            where = "is on the person's screen"
        # The figures stay off the model's result: the table shows them, and a model that has
        # them recites them.
        return (
            f"The table comparing the tracks with the market's average {where}. Reply with one "
            "or two sentences that repeat none of its figures, saying that the differences are "
            f"an estimate: {basis}."
        )

    async def set_mortgage_ceiling(self, amount: object) -> str:
        """States the mortgage's payment ceiling, the most its tracks' first payments together
        may be, in place of any its plan held, and returns it beside those payments today. A
        mortgage's ceiling is its folder's alone: no track holds one. Refuses a check that is
        not a mortgage folder, and a folder before its tracks are loaded, which has no plan to
        hold the ceiling."""
        folder = _require_folder(await self._check(), _holds_no_tracks("set_mortgage_ceiling"))
        ceiling = ceiling_argument(amount)
        tracks = await open_tracks(folder, self._deps)
        if not tracks:
            raise ToolError(
                "the folder holds no track yet, so it has no payments to hold against a "
                "ceiling; tell the person to load the mortgage first, and that a new mortgage's "
                "plan form takes the ceiling"
            )
        await self._deps.plans.set_ceiling(self._check_id, ceiling)
        await self._deps.sink.emit(
            self._check_id,
            CEILING_SET,
            {"payment_ceiling": str(ceiling), "ceiling_source": "stated"},
        )
        together = plan_totals(held for _, held in tracks).first_payment
        return summary(
            {
                "payment_ceiling": ceiling,
                "first_payment_total": shekels(together),
                "within_ceiling": together <= ceiling,
            }
        )

    async def set_track_terms(self, changes: Sequence[tuple[str, int]]) -> str:
        """Changes the terms of the folder's open tracks the model names, each to the months
        given, all together or not at all: every changed track is priced again at its term, and
        the change is kept only while the tracks' first payments together stay within the
        mortgage's payment ceiling, or come down when they were already above it. A mortgage
        with no ceiling keeps any change. Returns each changed track's first payment and the
        payments together before and after. Refuses a check that is not a mortgage folder, a
        name that is not exactly one open track's or is given twice, and a term the analyzer
        does not price."""
        folder = _require_folder(await self._check(), _holds_no_tracks("set_track_terms"))
        tracks = await open_tracks(folder, self._deps)
        names = [name for name, _ in changes]
        _require_open_tracks(names, [name for name, _ in tracks])
        if len(set(names)) != len(names):
            raise ToolError("each track is named once in a change; pass one term per track")
        held = dict(tracks)
        for name, term_months in changes:
            _require_term(term_months, LoanRequest(MORTGAGE_PURPOSE, held[name].principal, True))
        plan = await self._deps.plans.of_folder(self._check_id)
        assert plan is not None, f"folder {self._check_id} holds tracks and no plan"
        ceiling = plan.terms.payment_ceiling
        before = plan_totals(held.values()).first_payment
        async with self._deps.transaction():
            changed = []
            for name, term_months in changes:
                track = CheckTools(self._user_id, held[name].check_id, self._deps)
                try:
                    await track.save_term(term_months)
                except EngineError as error:
                    raise ToolError(
                        f"The engine refused to price {name} at {term_months} months: {error}; "
                        "nothing was saved"
                    ) from None
                if await track.recommendation_due():
                    await track.recommend()
                changed.append((name, term_months))
            priced = dict(await open_tracks(folder, self._deps))
            after = plan_totals(priced.values()).first_payment
            if ceiling is not None and after > ceiling and after >= before:
                raise ToolError(
                    f"the tracks' first payments together would be {shekels(after)}, above the "
                    f"mortgage's payment ceiling of {shekels(ceiling)} (they are "
                    f"{shekels(before)} now), so nothing was saved; tell the person these "
                    "figures, and that a longer term or a higher ceiling would let the change in"
                )
            await self._deps.sink.emit(
                self._check_id,
                MORTGAGE_TERMS_CHANGED,
                {
                    "changed": [
                        {
                            "check_id": priced[name].check_id,
                            "name": name,
                            "term_months": term_months,
                            "first_payment": str(priced[name].summary.first_payment),
                        }
                        for name, term_months in changed
                    ],
                    "first_payment": str(after),
                    "payment_ceiling": None if ceiling is None else str(ceiling),
                },
            )
        return summary(
            {
                "changed": "; ".join(
                    f"{name}: {term_months} months, first_payment "
                    f"{shekels(priced[name].summary.first_payment)}"
                    for name, term_months in changed
                ),
                "first_payment_total": shekels(after),
                "first_payment_total_before": shekels(before),
                "payment_ceiling": ceiling,
                "within_ceiling": None if ceiling is None else after <= ceiling,
            }
        )

    async def _planned_offer(self, folder: MortgageFolder) -> Mapping[str, str] | None:
        """The bank's offer the folder's plan was made from, under the folder's lender; None for
        a folder planned at the averages, pasted or loaded from the sample, and for one that
        holds no plan."""
        plan = await self._deps.plans.of_folder(self._check_id)
        if plan is None or plan.terms.offer is None:
            return None
        lender = folder.lender
        # The tracks of an offered plan load under the offer's bank, which names the folder.
        assert lender is not None, f"folder {self._check_id} holds an offer and names no lender"
        offer = plan.terms.offer
        return {
            "lender": lender,
            "fixed_rate": str(offer.fixed_rate),
            "prime_margin": str(offer.prime_margin),
            "linked_rate": str(offer.linked_rate),
        }

    async def track_statement(self, names: Sequence[str]) -> str:
        """The lines the person pasted about each open track the model names, as the lender's
        statement gave them on its date, for a detail the tracks line of the state message does
        not hold. Refuses a check that is not a mortgage folder, and a name that is not exactly
        one open track's, listing the open tracks' names."""
        folder = _require_folder(await self._check(), _holds_no_tracks("track_statement"))
        statements = await track_statements(folder, self._deps, archived=False)
        _require_open_tracks(names, [name for name, _ in statements])
        return "\n\n".join(text for name, text in statements if name in names)

    async def _record_tracks_added(
        self, created: Sequence[tuple[str, LoadedTrack]], skipped: Sequence[Skipped]
    ) -> None:
        """created pairs each new check's id with the track it holds."""
        await self._deps.sink.emit(
            self._check_id,
            MORTGAGE_TRACKS_ADDED,
            {
                "created": [
                    {
                        "check_id": check_id,
                        "position": track.position,
                        "name": track.name,
                        "amount": str(track.amount),
                        "term_months": track.term_months,
                    }
                    for check_id, track in created
                ],
                "skipped": [
                    {
                        "position": track.position,
                        "name": track.name,
                        "reason": track.reason,
                        "missing": list(track.missing),
                    }
                    for track in sorted(skipped, key=lambda track: track.position)
                ],
            },
        )

    async def _load_track(self, check_id: str, track: LoadedTrack, simulation: Simulation) -> None:
        """Fills the new check with the loaded track at the price taken of it, opened by the
        track's own lines of the person's message and track.loaded, so both come first in its
        conversation."""
        figures = simulation.figures
        assert figures.price is not None, "the engine prices every track it simulates"
        payment = None
        if track.next_payment is not None and payment_differs(
            figures.first_payment, track.next_payment
        ):
            payment = {"bank": str(track.next_payment), "computed": str(figures.first_payment)}
        await self._deps.sink.emit(check_id, MESSAGE_USER, {"text": track.excerpt})
        await self._deps.sink.emit(
            check_id,
            TRACK_LOADED,
            {
                "name": track.name,
                "amount": str(track.amount),
                "term_months": track.term_months,
                "rate_kind": (
                    "changing" if track.next_change_month is not None else track.track["rate_kind"]
                ),
                "rate_today": str(figures.price.rate_today),
                "cpi_linked": track.track["cpi_linked"],
                "next_change_month": _json_value(track.next_change_month),
                "lender": track.lender,
                "payment": payment,
                "source_check_id": self._check_id,
            },
        )
        tools = CheckTools(self._user_id, check_id, self._deps)
        await tools.set_loan(MORTGAGE_PURPOSE, str(track.amount), mortgage=True)
        await tools.save_term(track.term_months)
        await tools._write_options(
            await tools._priced_options(
                [{"tracks": [track.track]}],
                "offer",
                track.lender,
                None,
                None,
                existing=True,
                simulations=[simulation],
            )
        )
        await tools.recommend()

    async def recommend(self) -> str:
        """Code's recommendation, made whenever recommendation_due: the person's choice while it
        stays recommendable and fits the ceiling; else the cheapest in total of the options that
        fit it, or of them all without a ceiling, with the next cheapest that fits as the
        alternative; when none fits, the option of the lowest payment today, presented above
        the ceiling with the remedy for the model to offer."""
        check = _require_loan(await self._check(), "a recommendation")
        loan = check.loan
        options = await self._recommendable(check, loan)
        assert options, "a recommendation is due only while the check holds options to recommend"
        ceiling = check.payment_ceiling
        fitting = fitting_options(options, ceiling)
        latest = await self._deps.recommendations.latest(self._check_id)
        chosen = None
        if latest is not None and latest.person_choice is not None:
            chosen = next((o for o in fitting if o.id == latest.preferred_option_id), None)
        if chosen is not None:
            assert latest is not None and latest.person_choice is not None
            return await self._present(check, loan, options, chosen, latest.person_choice)
        if fitting:
            return await self._present(check, loan, options, fitting[0], None)
        lowest = min(options, key=lambda option: option.summary.peak_payment)
        return await self._present(check, loan, options, lowest, None)

    async def choose_option(self, option_id: str, person_words: str) -> str:
        """Recommends the option the person chose, which recommend keeps while it stays
        recommendable and fits the ceiling. Refused for an option of another amount or term, and
        for one whose highest payment in today's calculation is above the ceiling."""
        check = _require_loan(await self._check(), "a choice of option")
        await self._require_not_taken("choose_option")
        loan = check.loan
        words = quoted_choice(person_words)
        option = await self._option("option_id", option_id)
        options = await self._recommendable(check, loan)
        if option.id not in {held.id for held in options}:
            raise ToolError(
                f"option {option.id} is not one of the check's options for its loan amount and "
                "term; choose one from the offers line of the state message"
            )
        ceiling = check.payment_ceiling
        if ceiling is not None and not _fits(option, ceiling):
            raise choice_above_ceiling(
                f"option {option.id} has a highest monthly payment",
                option.summary.peak_payment,
                ceiling,
            )
        return await self._present(check, loan, options, option, words)

    async def report_taken(
        self,
        option_id: str,
        approved: Mapping[str, object],
        started_on: str | None,
    ) -> str:
        """Shows the person the loan they report taking on the offer option_id, to confirm: the
        offer's track with the terms of approved in place of its own (annual_rate, prime_spread,
        term_months), priced as an offer is; with none, the offer as it was saved. Nothing counts
        as taken until confirm_taken, and a later report replaces this one. Refused for an
        example, for the person's existing loan, and once a taken loan is confirmed."""
        _require_loan(await self._check(), "report_taken")
        await self._require_not_taken("report_taken")
        offer = await self._option("option_id", option_id)
        if offer.source != "offer" or offer.existing:
            raise ToolError(
                f"option_id: option {offer.id} is no lender's offer, and a loan is taken on an "
                "offer; save the lender's offer with save_offer first"
            )
        assert offer.lender is not None, "an offer names its lender"
        start = None if started_on is None else self._start_day(started_on)
        (track,) = cast(list[Mapping[str, object]], offer.loan["tracks"])
        stated = _approved_terms(track, approved)
        if stated == track:
            loan, figures = offer.loan, offer.summary
            structured = await self._saved_simulation(offer.id)
        else:
            loan = {**offer.loan, "tracks": [stated]}
            try:
                simulation = await self._deps.engine.simulate(loan)
            except EngineError as error:
                raise ToolError(
                    f"approved: the engine refused the loan: {error}; correct it and call "
                    "report_taken again"
                ) from None
            figures, structured = simulation.figures, simulation.structured
        taken = TakenLoan(
            check_id=self._check_id,
            offer_id=offer.id,
            lender=offer.lender,
            loan=loan,
            summary=figures,
            balances=_balances(structured),
            differs=stated != track,
            started_on=None,
            created_at=self._deps.clock(),
        )
        async with self._deps.transaction():
            await self._deps.taken.save(taken)
            await self._deps.sink.emit(
                self._check_id,
                TAKEN_PROPOSED,
                {
                    "offer": _option_data(offer),
                    "approved": _taken_option_data(taken),
                    "differs": taken.differs,
                    "started_on": _json_value(start),
                },
            )
        return TAKEN_ON_SCREEN

    async def confirm_taken(self, started_on: date, paid_out_on: date | None) -> TakenLoan:
        """Confirms the reported loan as the check's taken loan, with its first payment on
        started_on, which may be a day ahead for a loan signed before it starts. With the day the
        loan was paid out, the loan is priced again with its first period counted in the days
        between the two, so its figures and balances are the lender's for that first payment;
        with none, it keeps the figures of its report, a whole first month. Raises
        NoTakenLoanError when no report awaits confirmation, and EngineError for a first period
        the engine refuses."""
        reported = await self._deps.taken.of_check(self._check_id)
        if reported is None or reported.confirmed:
            raise NoTakenLoanError(self._check_id)
        confirmation: dict[str, object] = {}
        if paid_out_on is None:
            taken = replace(reported, started_on=started_on)
        else:
            (track,) = cast(list[Mapping[str, object]], reported.loan["tracks"])
            days = (started_on - paid_out_on).days
            loan = {**reported.loan, "tracks": [{**track, "first_period_days": days}]}
            simulation = await self._deps.engine.simulate(loan)
            taken = replace(
                reported,
                loan=loan,
                summary=simulation.figures,
                balances=_balances(simulation.structured),
                started_on=started_on,
                paid_out_on=paid_out_on,
            )
            confirmation = {
                "paid_out_on": paid_out_on.isoformat(),
                "result": simulation.structured,
            }
        async with self._deps.transaction():
            await self._deps.taken.save(taken)
            await self._deps.sink.emit(
                self._check_id,
                TAKEN_CONFIRMED,
                {
                    "offer_id": taken.offer_id,
                    "loan": _taken_option_data(taken),
                    "differs": taken.differs,
                    "started_on": started_on.isoformat(),
                    "balances": [str(balance) for balance in taken.balances],
                    **confirmation,
                },
            )
        return taken

    async def taken_paid(self, as_of: str | None) -> str:
        """What the person paid by the day as_of on the loan they confirmed taking, or by today
        with none: the payments due by it, split into principal and interest, with the interest
        ahead of it and the balance, to the shekel. A day before today is refused. The rows are
        those the loan's balances were saved from (_taken_simulation)."""
        taken, started_on = await self._confirmed_taken("taken_paid")
        today = self._deps.clock().date()
        day = today if as_of is None else _day_ahead(as_of, today)
        offer = await self._deps.options.get(self._check_id, taken.offer_id)
        simulation = await self._taken_simulation(
            taken, "taken_paid", "what they paid cannot be split into principal and interest"
        )
        table = schedule_table(replace(offer, loan=taken.loan, summary=taken.summary), simulation)
        paid = payments_made(started_on, day, taken.term_months)
        interest_paid = sum((Decimal(row["interest"]) for row in table["rows"][:paid]), Decimal(0))
        balance = taken.standing(day).balance
        return summary(
            {
                "as_of": day,
                "payments_made": f"{paid} of {taken.term_months}",
                "principal_paid": shekels(offer.principal - balance),
                "interest_paid": shekels(interest_paid),
                "interest_ahead": shekels(Decimal(table["totals"]["interest"]) - interest_paid),
                "balance": shekels(balance),
            }
        )

    async def if_prime_moves(
        self, steps: Sequence[Mapping[str, str]], option_id: str | None, as_of: str | None
    ) -> str:
        """A loan priced on prime moving as the person describes: each step a month (from_month,
        YYYY-MM) and the points prime moves then, held to the loan's end, the steps adding up.
        The loan is the option the model names, taken as first paid a month from today, or with
        no option, and for the option a loan was taken on, the loan the person confirmed taking,
        from the day of its first payment. A step takes effect with the loan's payment of its
        month, or with the first payment for a month before the loan starts. Returns the payment
        from each step's month with the loan's annual rate then, and the loan's whole interest
        and total paid, each amount beside today's terms, and with as_of the balance on that
        day. Refused for a loan at a fixed rate or of several tracks, for a month whose payment
        already fell due or that is past the loan's end, and once the rate the engine starts
        from is no longer the one the loan was priced with."""
        today = self._deps.clock().date()
        subject = await self._priced_loan(_IF_PRIME_MOVES, "prime moving", option_id, today)
        (track,) = subject.tracks
        if track["rate_kind"] != "prime":
            raise ToolError(
                f"{_IF_PRIME_MOVES}: the loan's rate is fixed, so prime does not move its "
                "payments; tell the person so in one sentence"
            )
        if not steps:
            raise ToolError("steps: pass at least one month with the points prime moves in it")
        day = None if as_of is None else _day_ahead(as_of, today)
        started_on, term = subject.started_on, cast(int, track["term_months"])
        due = payments_made(started_on, today, term)
        moves = sorted(
            (_payment_in(step["from_month"], started_on, today, due, term), step) for step in steps
        )
        try:
            stepped = await self._deps.engine.simulate_prime_steps(
                subject.loan, [(payment, Decimal(step["points"])) for payment, step in moves]
            )
        except EngineError as error:
            raise ToolError(f"steps: the engine refused them: {error}") from None
        rows = subject.rows
        if stepped.rate_today != Decimal(rows[0]["annual_rate"]):
            raise subject.rates_moved
        interest = interest_total(track, stepped.total_paid, term)
        interest_today = interest_total(track, subject.total_paid, term)
        answer: dict[str, object] = {}
        if subject.start_assumed:
            answer["first_payment"] = f"assumed on {started_on}, a month from today; say so"
        answer |= {
            "prime_moves": ", ".join(
                f"{step['points']} points from {step['from_month']} (payment {payment} of {term})"
                for payment, step in moves
            ),
            "payments": ", ".join(
                f"from {step['from_month']} {shekels(stepped.payments[payment - 1])} at "
                f"{stepped.rates[payment - 1].normalize():f}% "
                f"({shekels(Decimal(rows[payment - 1]['payment']))} on today's terms)"
                for payment, step in moves
            ),
            "interest_total": f"{shekels(interest)} ({shekels(interest_today)} on today's terms)",
            "interest_difference": shekels(interest - interest_today),
            "total_paid": (
                f"{shekels(stepped.total_paid)} ({shekels(subject.total_paid)} on today's terms)"
            ),
        }
        if day is not None:
            paid = payments_made(started_on, day, term)
            principal = Decimal(cast(str | int, track["principal"]))
            balance, balance_today = (
                (balances[paid - 1] if paid else principal)
                for balances in (stepped.balances, _balances_of(rows))
            )
            answer["as_of"] = day
            answer["balance"] = f"{shekels(balance)} ({shekels(balance_today)} on today's terms)"
        return summary(answer)

    async def if_repaid_early(self, amount: str, option_id: str | None) -> str:
        """A loan priced on a sum the person repays early, today. The loan is the option the
        model names, or with no option the loan the person confirmed taking, or while they
        confirmed none the check's one offer; with several offers and no option the refusal has
        the model ask which. A taken loan repays the sum right after the payments that fell due
        by today; an option not taken, before its first payment. Returns the balance before and
        after the sum, and the payments still ahead three ways: as they are, at a lower payment
        over the same months, and over fewer months at a payment no higher than today's, each
        with its interest. Before any fee the lender charges for the repayment. Refused for a
        loan of several tracks or with a balloon, for a sum that leaves no balance, for a loan
        whose payments all fell due, and once the rate the engine prices with is no longer the
        one the loan was priced with."""
        today = self._deps.clock().date()
        if option_id is None and not await self._has_confirmed_taken():
            option_id = await self._only_offer(_IF_REPAID_EARLY)
        subject = await self._priced_loan(_IF_REPAID_EARLY, "an early repayment", option_id, today)
        (track,) = subject.tracks
        term = cast(int, track["term_months"])
        paid = 0 if subject.start_assumed else payments_made(subject.started_on, today, term)
        if paid == term:
            raise ToolError(
                f"{_IF_REPAID_EARLY}: every payment of the loan already fell due, so nothing "
                "is left to repay; tell the person so in one sentence"
            )
        sum_repaid = Decimal(amount)
        try:
            repaid = await self._deps.engine.simulate_early_repayment(track, paid, sum_repaid)
        except EngineError as error:
            raise ToolError(
                f"amount: the engine refused it: {error}. Tell the person so in one sentence"
            ) from None
        if repaid.rate_today != Decimal(subject.rows[0]["annual_rate"]):
            raise subject.rates_moved
        cost = "interest and linkage" if track["cpi_linked"] else "interest"
        unchanged, lower, shorter = repaid.unchanged, repaid.lower_payment, repaid.shorter_term

        def ahead(outcome: PaymentsAhead) -> str:
            return (
                f"{outcome.term_months} payments from {shekels(outcome.payment)} a month, "
                f"{cost} still ahead {shekels(outcome.interest)}"
            )

        def saved(outcome: PaymentsAhead) -> str:
            return f"{shekels(unchanged.interest - outcome.interest)} of {cost} saved"

        answer: dict[str, object] = {}
        if subject.start_assumed:
            answer["loan"] = (
                f"option {option_id}, not taken: the sum is priced as repaid before its first "
                "payment, which is a loan smaller by the sum; say so"
            )
        else:
            answer["payments_made"] = f"{paid} of {term}"
        answer |= {
            "balance": (
                f"{shekels(repaid.balance)} before the repayment, "
                f"{shekels(repaid.balance - sum_repaid)} after it"
            ),
            "with_no_repayment": ahead(unchanged),
            "lower_payment": (
                f"{ahead(lower)} ({shekels(unchanged.payment - lower.payment)} less a month, "
                f"{saved(lower)})"
            ),
            "shorter_term": (
                f"{ahead(shorter)} ({unchanged.term_months - shorter.term_months} payments "
                f"fewer, {saved(shorter)})"
            ),
            "fee": "the figures are before any early repayment fee the lender charges; say so",
        }
        if subject.start_assumed:
            answer["then"] = (
                "end by saying these are an offer's figures, and that once the person reports "
                "the loan as taken, the same question is answered from its balance and dates"
            )
        return summary(answer)

    async def _has_confirmed_taken(self) -> bool:
        taken = await self._deps.taken.of_check(self._check_id)
        return taken is not None and taken.confirmed

    async def _only_offer(self, tool: str) -> str:
        """The id of the check's one real offer; a refusal for tool that lists the offers when
        it holds several, and one that says so when it holds none."""
        offers = [option for option in await self._options() if option.source == "offer"]
        if len(offers) == 1:
            return offers[0].id
        if not offers:
            raise ToolError(
                f"{tool}: the check holds no taken loan and no offer to price; tell the person "
                "so in one sentence. To price an example, pass its option_id"
            )
        raise ToolError(
            f"{tool}: the check holds no taken loan and several offers, so ask the person "
            f"which offer they mean, with ask and one choice per offer, then call again with "
            f"its option_id. The offers: {option_names(offers)}"
        )

    async def _priced_loan(
        self, tool: str, what: str, option_id: str | None, today: date
    ) -> "_PricedLoan":
        """The loan tool prices on what: the confirmed taken loan for no option and for the
        option it was taken on, any other option as first paid a month from today."""
        taken = await self._deps.taken.of_check(self._check_id)
        confirmed = taken is not None and taken.started_on is not None
        if option_id is None or (confirmed and cast(TakenLoan, taken).offer_id == option_id):
            taken, started_on = await self._confirmed_taken(tool)
            cannot = f"the loan cannot be priced on {what}"
            (base,) = (await self._taken_simulation(taken, tool, cannot))["tracks"]
            return _PricedLoan(
                loan=taken.loan,
                started_on=started_on,
                start_assumed=False,
                total_paid=taken.summary.total_paid,
                rows=base["schedule"],
                rates_moved=_rates_moved(tool, cannot),
            )
        option = await self._option("option_id", option_id)
        if len(cast(list[object], option.loan["tracks"])) != 1:
            raise ToolError(
                f"{tool}: option {option_id!r} has several tracks, and {what} is priced for a "
                "loan of one track; tell the person so in one sentence"
            )
        (base,) = (await self._saved_simulation(option.id))["tracks"]
        return _PricedLoan(
            loan=option.loan,
            started_on=_a_month_after(today),
            start_assumed=True,
            total_paid=option.summary.total_paid,
            rows=base["schedule"],
            rates_moved=ToolError(
                f"{tool}: the rates option {option_id!r} was priced with have moved since it "
                f"was saved, so it cannot be priced on {what}; tell the person so in one "
                "sentence"
            ),
        )

    async def _confirmed_taken(self, tool: str) -> tuple[TakenLoan, date]:
        """The check's taken loan and the day of its first payment; a refusal for tool while
        the person confirmed none."""
        taken = await self._deps.taken.of_check(self._check_id)
        if taken is None or taken.started_on is None:
            raise ToolError(
                f"{tool}: the check holds no taken loan the person confirmed; when they say "
                "they took one of the offers, call report_taken"
                + (
                    "; to price an offer they have not taken, pass its option_id"
                    if tool in (_IF_PRIME_MOVES, _IF_REPAID_EARLY)
                    else ""
                )
            )
        return taken, taken.started_on

    async def _taken_simulation(
        self, taken: TakenLoan, tool: str, cannot: str
    ) -> Mapping[str, Any]:
        """The month-by-month simulation the confirmed loan's balances were saved from: the one
        its taken.confirmed event holds, for a loan priced at its confirmation from the day it
        was paid out. A loan confirmed with no such day has the offer's saved simulation, or
        when approved on other terms the engine's simulation of them, refused for tool once the
        engine prices them otherwise than on the day of the report, as it does after prime or
        the index assumption moves."""
        (confirmed, *_) = reversed(await self._deps.sink.all_of(self._check_id, TAKEN_CONFIRMED))
        if "result" in confirmed:
            return cast(Mapping[str, Any], confirmed["result"])
        if not taken.differs:
            return await self._saved_simulation(taken.offer_id)
        structured = (await self._deps.engine.simulate(taken.loan)).structured
        if _balances(structured) != taken.balances:
            raise _rates_moved(tool, cannot)
        return structured

    async def withdraw_taken(self) -> None:
        """Takes back the check's report of a taken loan, confirmed or not, so the check compares
        its offers again. Raises NoTakenLoanError when it holds none, and TakenLoanEndedError
        once every payment of a confirmed loan fell due: a loan that ran its whole term was
        taken."""
        taken = await self._deps.taken.of_check(self._check_id)
        if taken is None:
            raise NoTakenLoanError(self._check_id)
        if taken.confirmed and taken.standing(self._deps.clock().date()).months_left == 0:
            raise TakenLoanEndedError(self._check_id)
        async with self._deps.transaction():
            await self._deps.taken.remove(self._check_id)
            await self._deps.sink.emit(self._check_id, TAKEN_WITHDRAWN, {})

    def _start_day(self, started_on: str) -> date:
        return _day("started_on", started_on, "omit it and the person gives it on the card")

    async def _present(
        self,
        check: LoanCheck,
        loan: LoanRequest,
        options: list[Option],
        preferred: Option,
        person_choice: str | None,
    ) -> str:
        """Saves and shows the recommendation of preferred, with the cheapest other option that
        fits as the alternative, and returns what the model explains the card from."""
        ceiling = check.payment_ceiling
        alternative = next(
            (option for option in fitting_options(options, ceiling) if option.id != preferred.id),
            None,
        )
        named = [preferred] if alternative is None else [preferred, alternative]
        all_options = await self._options()
        only_option = not compares_options(
            all_options, [option.id for option in named], check.term_months
        )
        above_ceiling = (
            None
            if ceiling is None or _fits(preferred, ceiling)
            else await self._above_ceiling(check, loan, ceiling, preferred, options)
        )
        shorter = (
            None
            if ceiling is None or above_ceiling is not None
            else await self._shorter_term(preferred, ceiling)
        )
        reasoning = _why(preferred, options, ceiling, person_choice, only_option)
        previous = await self._deps.recommendations.latest(self._check_id)
        recommendation = Recommendation(
            check_id=self._check_id,
            preferred_option_id=preferred.id,
            alternative_option_id=None if alternative is None else alternative.id,
            reasoning=reasoning,
            loan_amount=loan.amount,
            payment_ceiling=ceiling,
            created_at=self._deps.clock(),
            person_choice=person_choice,
        )
        await self._deps.recommendations.save(recommendation)
        await self._deps.sink.emit(
            self._check_id,
            RECOMMENDATION_PRESENTED,
            {
                "loan_amount": str(loan.amount),
                "payment_ceiling": _json_value(ceiling),
                "ceiling_source": check.ceiling_source,
                "checked": recommendation.checked,
                "preferred": _option_data(preferred),
                "alternative": None if alternative is None else _option_data(alternative),
                "reasoning": reasoning,
            },
        )
        data: dict[str, object] = {
            "recommendation": "presented",
            "chosen_by": "the person" if person_choice is not None else _RULE_TEXT,
            "preferred_option_id": preferred.id,
            "alternative_option_id": recommendation.alternative_option_id,
            "loan_amount": loan.amount,
            "payment_ceiling": ceiling,
            "checked": recommendation.checked,
        }
        data["preferred_figures"] = figures_text(preferred)
        data["preferred_price"] = price_text(preferred)
        if alternative is not None:
            data["alternative_figures"] = figures_text(alternative)
            data["alternative_price"] = price_text(alternative)
        if only_option:
            data["only_option"] = _ONLY_OPTION
        if previous is not None and previous.preferred_option_id == preferred.id:
            data["preferred_unchanged"] = (
                PREFERRED_UNCHANGED if shorter is None else _PREFERRED_UNCHANGED_WITH_CARD
            )
        if ceiling is not None and above_ceiling is None:
            data["preferred_ceiling_margin"] = ceiling_margin(
                preferred.summary.peak_payment, ceiling
            )
            if alternative is not None:
                data["alternative_ceiling_margin"] = ceiling_margin(
                    alternative.summary.peak_payment, ceiling
                )
        if above_ceiling is not None:
            data["next_step"] = above_ceiling
        elif shorter is not None:
            data["next_step"] = _shorter_term_step(shorter)
        return summary(data)

    async def recommendation_due(self) -> bool:
        """Whether the person's card no longer describes the check, so recommend brings it up to
        date: the check holds options it can recommend (of its loan amount and term) and has no
        recommendation, or one made for another amount or ceiling, one naming an option it can
        no longer recommend, or one older than an option it can."""
        check = await self._check()
        if not isinstance(check, LoanCheck):
            return False
        taken = await self._deps.taken.of_check(self._check_id)
        if taken is not None and taken.confirmed:
            return False
        amount = check.loan.amount
        options = [
            option
            for option in await self._options()
            if option.principal == amount and option.for_term(check.term_months)
        ]
        if not options:
            return False
        recommendation = await self._deps.recommendations.latest(self._check_id)
        if recommendation is None:
            return True
        current = {option.id for option in options}
        return (
            recommendation.loan_amount != amount
            or recommendation.payment_ceiling != check.payment_ceiling
            or not current.issuperset(recommendation.named_option_ids)
            or any(option.created_at > recommendation.created_at for option in options)
        )

    async def _shorter_term(self, preferred: Option, ceiling: Decimal) -> _ShorterTerm | None:
        """When the preferred option fits the ceiling and its term may move (an example, or an
        offer that leaves its term open), the shortest term at which its track still fits, by
        the engine's offer search, with the total it saves. When no shorter term fits, the
        nearest one TERM_STEP months below, if its highest payment today passes the ceiling by
        no more than CEILING_NEAR_MISS of it; None otherwise, for a term within the option's
        grace period and for a balloon on the whole loan, whose end sum a shorter term only brings
        closer."""
        if preferred.source == "offer" and preferred.max_term_months is None:
            return None
        (track,) = cast(list[Mapping[str, object]], preferred.loan["tracks"])
        if whole_balloon(track):
            return None
        from_term = cast(int, track["term_months"])
        found = await self._deps.engine.offer_term(track, ceiling)
        if not found.comfortable:
            return None
        term = found.term_months if found.term_months < from_term else _nearest_shorter(from_term)
        if term < MIN_TERM or term <= grace_months_of(track):
            return None
        shorter = {**track, "term_months": term}
        figures = (await self._deps.engine.simulate({"tracks": [shorter]})).figures
        if figures.peak_payment > _near_miss_limit(ceiling):
            return None
        # Rounded up, so a near miss the person accepts as their ceiling fits it.
        peak = figures.peak_payment.quantize(Decimal(1), ROUND_CEILING)
        return _ShorterTerm(
            term_months=term,
            from_term_months=from_term,
            first_payment=figures.lasting_payment,
            peak_payment=peak,
            above=None if within_ceiling(figures.peak_payment, ceiling) else peak - ceiling,
            saving=(preferred.summary.total_paid - figures.total_paid).quantize(Decimal(1)),
        )

    async def _above_ceiling(
        self,
        check: LoanCheck,
        loan: LoanRequest,
        ceiling: Decimal,
        preferred: Option,
        options: list[Option],
    ) -> str:
        """What the result tells the model when no saved option for the term fits the ceiling:
        the two payments and the remedy."""
        payments = (
            f"the preferred option {preferred.id} has a highest monthly payment of "
            f"{preferred.summary.peak_payment}, above the payment_ceiling of {ceiling}"
        )
        return (
            f"{payments}, and no saved option for the term fits, so the card marks the "
            "recommendation above the ceiling; say so in one sentence with both payments. "
            "Do not ask for a new ceiling yourself: after the person's own change to the loan "
            "amount or term, the page asks for it after your reply. "
            + (
                _LONGER_TERMS_FOLLOW.format(longest=preferred.max_term_months)
                if await self._fits_on_terms_card(preferred, ceiling)
                else await self._remedy(check, loan, ceiling, options)
            )
            + await self._falling_payment(preferred, ceiling)
        )

    async def _falling_payment(self, option: Option, ceiling: Decimal) -> str:
        """What the result adds for an option above the ceiling that is repaid by equal
        principal: its payment falls, so the months above the ceiling are its first ones, and
        raising the ceiling to its highest payment is a remedy of its own. Empty for an option
        repaid another way."""
        (track,) = cast(list[Mapping[str, object]], option.loan["tracks"])
        if track["method"] != "equal_principal":
            return ""
        (priced,) = (await self._saved_simulation(option.id))["tracks"]
        payments = [Decimal(row["payment"]) for row in priced["schedule"]]
        above = [month for month, payment in enumerate(payments, start=1) if payment > ceiling]
        assert above, "an option above the ceiling has a month whose payment passes it"
        within = (
            "still above the ceiling"
            if above[-1] == len(payments)
            else f"and at or below the ceiling from month {above[-1] + 1} of {len(payments)}"
        )
        return _FALLING_PAYMENT.format(
            first=payments[0],
            last=payments[-1],
            within=within,
            raised=option.summary.peak_payment.quantize(Decimal(1), ROUND_CEILING),
        )

    async def _remedy(
        self, check: LoanCheck, loan: LoanRequest, ceiling: Decimal, options: list[Option]
    ) -> str:
        """What the model offers the person when no saved option for the term fits the ceiling.
        A check with real offers is measured by its offers alone. Without one, in order: the
        shortest term up to the loan's longest at which a lender example fits, naming the tracks
        that do; the largest loan that fits at the confirmed term, or at the longest term when
        the person confirmed none; that no loan fits."""
        offers = [option for option in options if option.source == "offer"]
        if offers:
            return await self._offer_remedy(offers, ceiling)
        term = await self._comfortable_term(loan, ceiling, any_track=True)
        if term is not None:
            tracks = [
                f"the {track['rate_kind']} track, with a highest monthly payment of "
                f"{figures.peak_payment},"
                for track, figures in await self._lender_examples(loan, term)
                if within_ceiling(figures.peak_payment, ceiling)
            ]
            assert tracks, "the engine's term search found a term at which a lender example fits"
            return (
                f"At {term} months {' and '.join(tracks)} fits the ceiling: offer the person that "
                "term once, and once they choose it call set_term, save that option and "
                f"recommend again. {_PERSON_DECIDES}"
            )
        longest = max_term(loan)
        confirmed = longest if check.term_months is None else check.term_months
        largest = await self._largest_loan(loan, ceiling, confirmed)
        if largest is not None:
            return (
                f"no term up to {longest} months fits a loan of {loan.amount}; the largest loan "
                f"that fits at {confirmed} months is {largest}. Tell the person and ask whether to "
                f"borrow less or put in more own capital. {_PERSON_DECIDES}"
            )
        return (
            f"no loan the analyzer prices fits a payment_ceiling of {ceiling}, at any term; "
            f"tell the person. {_PERSON_DECIDES}"
        )

    # The engine's ceiling searches take a positive ceiling. A zero ceiling, which finances with no
    # room for a payment give, fits no loan at any term.

    async def _comfortable_term(
        self, loan: LoanRequest, ceiling: Decimal, *, any_track: bool
    ) -> int | None:
        if ceiling == 0:
            return None
        return await self._deps.engine.comfortable_term(
            loan.amount, ceiling, any_track=any_track, mortgage=loan.mortgage
        )

    async def _largest_loan(
        self, loan: LoanRequest, ceiling: Decimal, term_months: int
    ) -> Decimal | None:
        if ceiling == 0:
            return None
        return await self._deps.engine.largest_loan(ceiling, term_months, mortgage=loan.mortgage)

    async def _offer_remedy(self, offers: list[Option], ceiling: Decimal) -> str:
        """The shortest term, within what each offer allows, at which an offer that leaves its
        term open fits the ceiling, naming the offers that fit there; else that no offer fits at
        any term it allows. No term is a remedy for a balloon on the whole loan: a longer one never
        lowers its payment, and a shorter one repays the whole loan sooner."""
        fitting: list[tuple[int, Option]] = []
        balloons = []
        for offer in offers:
            (track,) = cast(list[Mapping[str, object]], offer.loan["tracks"])
            if whole_balloon(track):
                balloons.append(offer.id)
                continue
            if offer.max_term_months is None or ceiling == 0:
                continue
            longest = {**track, "term_months": offer.max_term_months}
            found = await self._deps.engine.offer_term(longest, ceiling)
            if found.comfortable:
                fitting.append((found.term_months, offer))
        if fitting:
            term = min(months for months, _ in fitting)
            named = " and ".join(
                f"option {offer.id}" for months, offer in fitting if months == term
            )
            return (
                f"At {term} months {named} fits the ceiling, within the term its lender allows: "
                "offer the person that term once, and once they choose it call set_term, which "
                f"prices the open offers at it, and recommend again. {_PERSON_DECIDES}"
            )
        if len(balloons) == len(offers):
            return (
                "no saved offer fits the ceiling, and each is a balloon on the whole loan, whose "
                "payment a longer term does not lower: suggest no other term; tell the person, and "
                f"suggest borrowing less. {_PERSON_DECIDES}"
            )
        kept_term = (
            f" (suggest no other term for a balloon on the whole loan: {', '.join(balloons)})"
            if balloons
            else ""
        )
        return (
            "no saved offer fits the ceiling at any term its lender allows; tell the person, and "
            f"suggest asking the lenders for a longer term{kept_term} or borrowing less. "
            f"{_PERSON_DECIDES}"
        )

    _figure_missing_step = "open the offer form with ask_offer"
    _interest_only = False
    _unread_structures = "a balloon or a grace period"

    def _reads(self, track: Mapping[str, object]) -> bool:
        return not _has_balloon_or_grace(track)

    def _taken_track(self, track: Mapping[str, object], amount: Decimal) -> Mapping[str, object]:
        """A loan's offer is priced as quoted."""
        return track

    def _takes_principal(self, principal: Decimal, loan_amount: Decimal) -> bool:
        return principal == loan_amount

    async def _option(self, argument: str, option_id: str) -> Option:
        """The option the model names; the refusal of an id the check does not hold lists the
        options it can recommend, so the next call names one of them."""
        try:
            return await self._deps.options.get(self._check_id, option_id)
        except KeyError:
            check = _require_loan(await self._check(), "a recommendation")
            held = option_names(await self._recommendable(check, check.loan))
            raise ToolError(
                f"{argument}: this check has no option {option_id!r}; the options it can "
                f"recommend are: {held}"
            ) from None


def _approved_terms(
    track: Mapping[str, object], approved: Mapping[str, object]
) -> Mapping[str, object]:
    """The offer's track with the terms its lender approved in place of its own. A rate of the
    other kind of track is refused, since an approval changes a track's number, not its kind."""
    other = {"fixed": "prime_spread", "prime": "annual_rate"}[cast(str, track["rate_kind"])]
    if other in approved:
        raise ToolError(
            f"approved: the offer is a {track['rate_kind']} track, which has no {other}; pass the "
            "approved rate under the offer's own kind, or save the approved loan as a new offer "
            "with save_offer and report that one"
        )
    return {**track, **approved}


def _day(name: str, value: str, otherwise: str) -> date:
    """The day a tool argument states; a refusal names the argument and what to do otherwise."""
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ToolError(
            f"{name}: {value!r} is not a date; pass it as YYYY-MM-DD, or {otherwise}"
        ) from None


def _day_ahead(as_of: str, today: date) -> date:
    """The day as_of states, today or one after it."""
    day = _day("as_of", as_of, "omit it for today")
    if day < today:
        raise ToolError(
            f"as_of: {day} is before today, {today}; pass today or a day ahead, or omit it for "
            "today"
        )
    return day


_IF_PRIME_MOVES: Final = "if_prime_moves"
_IF_REPAID_EARLY: Final = "if_repaid_early"


@dataclass(frozen=True)
class _PricedLoan:
    """The loan if_prime_moves or if_repaid_early prices, with what its figures on today's
    terms are read from."""

    loan: Mapping[str, object]
    started_on: date
    """The day of the first payment."""
    start_assumed: bool
    """Whether started_on is assumed, for a loan not taken, as against given by the person."""
    total_paid: Decimal
    rows: Sequence[Mapping[str, Any]]
    """The saved month-by-month simulation of the loan's one track on today's terms."""
    rates_moved: ToolError
    """The refusal once the engine starts from another rate than rows were priced with."""

    @property
    def tracks(self) -> list[Mapping[str, object]]:
        return cast(list[Mapping[str, object]], self.loan["tracks"])


def _a_month_after(day: date) -> date:
    """The same day of the next month, or that month's last day when it has no such day."""
    year, month = divmod(day.year * 12 + day.month, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def _balances_of(rows: Sequence[Mapping[str, Any]]) -> tuple[Decimal, ...]:
    """The balance left after each payment of a simulated track's schedule."""
    return tuple(Decimal(row["balance"]) for row in rows)


def _payment_in(from_month: str, started_on: date, today: date, due: int, term: int) -> int:
    """The number of the loan's payment that falls in from_month, YYYY-MM, the first for a month
    before the loan starts; a refusal for a month before today's, one whose payment already fell
    due, and one past the loan's last."""
    try:
        month = date.fromisoformat(f"{from_month}-01")
    except ValueError:
        raise ToolError(f"from_month: {from_month!r} is not a month; pass it as YYYY-MM") from None
    start = started_on.year * 12 + started_on.month
    payment = month.year * 12 + month.month - start + 1
    passed = (month.year, month.month) < (today.year, today.month)
    if passed or 1 <= payment <= due or payment > term:
        first, last = (divmod(start + number - 2, 12) for number in (due + 1, term))
        raise ToolError(
            f"from_month: {from_month} is not ahead in the loan, whose payments still to come "
            f"run from {first[0]}-{first[1] + 1:02d} to {last[0]}-{last[1] + 1:02d}; pass a "
            "month between them"
        )
    return max(payment, 1)


def _rates_moved(tool: str, cannot: str) -> ToolError:
    """The refusal of a taken loan's tool once the engine no longer prices the loan as on the
    day the person reported it."""
    return ToolError(
        f"{tool}: the rates the loan was priced with have moved since the person reported it, "
        f"so {cannot}. Tell them so in one sentence, with the balance and the months left of "
        "the taken_loan line"
    )


def _balances(structured: Mapping[str, object]) -> tuple[Decimal, ...]:
    """The balance left after each monthly payment of the engine's simulation of one track."""
    (priced,) = cast(list[Mapping[str, Any]], structured["tracks"])
    return _balances_of(priced["schedule"])


def _taken_option_data(taken: TakenLoan) -> dict[str, object]:
    """The taken loan in the shape of an option's data, so the page draws it as it draws one."""
    return {
        "option_id": taken.offer_id,
        "loan": taken.loan,
        "source": "offer",
        "lender": taken.lender,
        "offer_date": None,
        "max_term_months": None,
        "figures": taken.summary.to_json(),
        "existing": False,
    }


def option_names(options: Sequence[Option]) -> str:
    """The options by id, lender and track, as a refusal lists those the model may name."""
    held = [
        f"{option.id} ({_inline({'lender': option.lender, 'track': track_text(option)})})"
        for option in options
    ]
    return "; ".join(held) if held else "none"


def quoted_choice(person_words: str) -> str:
    """What the person said when they chose an option; a choice that quotes nothing is refused."""
    words = person_words.strip()
    if not words:
        raise ToolError("person_words is empty; quote what the person said they choose")
    return words


def choice_above_ceiling(chosen: str, payment: Decimal, ceiling: Decimal) -> ToolError:
    """The refusal of a choice that passes the ceiling. chosen says what the choice is and which
    payment of it is tested, up to the word before the amount."""
    return ToolError(
        f"{chosen} of {payment}, above the payment_ceiling of "
        f"{ceiling}, so it is not recommended; tell the person in one sentence, with both "
        "amounts, and that a higher ceiling would let them choose it"
    )


def _refused(error: EngineError) -> SkipReason:
    """The reason a track the engine refused is skipped, by the field its message names; a
    refusal that names none is taken as the rate's, the figure most often misread."""
    message = str(error)
    # A refused change month names term_months too, as the bound it must stay below.
    if "rate_changes_after_months" in message:
        return "change"
    if "principal" in message:
        return "amount"
    if "term_months" in message:
        return "term"
    return "rate"


def _require_loan(check: Check, needed_by: str) -> LoanCheck:
    """check as the check of a loan; a folder and a check with no loan yet are refused."""
    if isinstance(check, LoanCheck):
        return check
    if isinstance(check, MortgageFolder):
        raise ToolError(FOLDER_HOLDS_NO_LOAN)
    raise ToolError(
        f"{needed_by} needs the loan; ask the person for the amount and call set_loan first"
    )


def _require_folder(check: Check, refusal: str) -> MortgageFolder:
    """check as a mortgage folder; any other check is refused with refusal."""
    if not isinstance(check, MortgageFolder):
        raise ToolError(refusal)
    return check


def _holds_no_tracks(tool: str) -> str:
    return f"this check is not a mortgage folder and holds no tracks; answer without {tool}"


def _require_borrowing(check: Check) -> BorrowingCheck:
    """check as one that may hold a loan, finances and a ceiling: any check but a folder."""
    if isinstance(check, NewCheck | LoanCheck):
        return check
    raise ToolError(FOLDER_HOLDS_NO_LOAN)


def _held_reading(offer: AwaitingOffer, kind: ReadingKind) -> Reading:
    chosen = [reading for reading in offer.readings if reading.kind == kind]
    if not chosen:
        held = ", ".join(reading.kind for reading in offer.readings)
        raise ToolError(f"awaiting offer {offer.id} has no {kind} reading; choose one of {held}")
    (reading,) = chosen
    return reading


def _replaced_offers(held: Sequence[Option], replaces: Sequence[str]) -> list[Option]:
    """The saved offers a correction names; an id of anything else is refused with the ids it
    may name, since an example is never corrected and an awaiting offer is no saved option."""
    offers = {option.id: option for option in held if option.source == "offer"}
    for option_id in replaces:
        if option_id not in offers:
            what = "an example" if any(option.id == option_id for option in held) else "no option"
            raise ToolError(
                f"replaces names {option_id!r}, {what} of this check; the saved offers are: "
                f"{', '.join(offers) if offers else 'none'}. Pass the option_id of the offer the "
                "person corrects, from offers in the state message, or omit replaces for a new "
                "offer"
            )
    return [offers[option_id] for option_id in dict.fromkeys(replaces)]


def _keeping_rate_change(loan: Mapping[str, object], loaded: Option) -> Mapping[str, object]:
    """The correction of the existing loan, with the month its rate changes taken from the
    track it corrects when the correction leaves it out: the person corrects the figure they
    found misread, not every figure of the track."""
    (track,) = cast(list[Mapping[str, object]], loan["tracks"])
    (corrected,) = cast(list[Mapping[str, object]], loaded.loan["tracks"])
    change = corrected.get("rate_changes_after_months")
    if change is None or track["rate_kind"] != "fixed" or "rate_changes_after_months" in track:
        return loan
    return {**loan, "tracks": [{**track, "rate_changes_after_months": change}]}


def _quote_of(offer: AwaitingOffer) -> _Quote:
    return _Quote(
        offer.lender,
        offer.amount,
        offer.term_months,
        offer.stated_rate,
        offer.monthly_payment,
        offer.type_words,
    )


def _awaiting_data(offer: AwaitingOffer) -> dict[str, object]:
    return {
        "awaiting_id": offer.id,
        "lender": offer.lender,
        "amount": str(offer.amount),
        "term_months": offer.term_months,
        "max_term_months": offer.max_term_months,
        "monthly_payment": _json_value(offer.monthly_payment),
        "payment_rate": _json_value(offer.payment_rate),
        "type_words": list(offer.type_words),
        "readings": [reading.to_json() for reading in offer.readings],
        "likely": offer.likely,
        "prime": str(offer.prime),
        "rate_as_of": offer.rate_as_of.isoformat(),
    }


def _term_basis(
    kind: Literal["first_payment_target", "ceiling"], amount: Decimal, fits: bool
) -> dict[str, object]:
    """How the term card's proposed term was chosen: the shortest term whose payment stays under
    amount, the first payment the card assumes or the check's ceiling; fits is False when even
    the longest term does not."""
    return {"kind": kind, "amount": str(amount), "fits": fits}


def _single_term(option: Option) -> int:
    """The term of an option's one track."""
    (track,) = cast(list[Mapping[str, object]], option.loan["tracks"])
    return cast(int, track["term_months"])


def _compared_terms(current: int, direction: TermDirection, longest: int) -> list[int]:
    """The terms a comparison prices beside the current one: the next whole multiples of
    TERM_STEP in the direction asked, within MIN_TERM and the longest term the lender allows. A
    current term between two multiples, such as 70, moves first to the next multiple in that
    direction (66 shorter, 72 longer)."""
    if direction == "shorter":
        first = _nearest_shorter(current)
        terms = [first - TERM_STEP * step for step in range(_COMPARED_TERMS)]
        return [term for term in terms if term >= MIN_TERM]
    first = (current // TERM_STEP + 1) * TERM_STEP
    terms = [first + TERM_STEP * step for step in range(_COMPARED_TERMS)]
    return [term for term in terms if term <= longest]


def _nearest_shorter(current: int) -> int:
    """The nearest whole multiple of TERM_STEP below the current term; below MIN_TERM when the
    current term is already the shortest."""
    return (current - 1) // TERM_STEP * TERM_STEP


def _near_miss_limit(ceiling: Decimal) -> Decimal:
    """The highest payment today a shorter term may have and still be offered."""
    return ceiling * (1 + CEILING_NEAR_MISS)


def _term_row(term_months: int, figures: OptionFigures) -> dict[str, object]:
    """One row of the terms card: the first payment past any grace period, the highest at today's
    rates, the worst history holds (None for a payment that never changes) and the total."""
    return {
        "term_months": term_months,
        "first_payment": str(figures.lasting_payment),
        "peak_payment": str(figures.peak_payment),
        "worst_payment": _json_value(figures.worst_peak_payment),
        "total_paid": str(figures.total_paid),
    }


def _no_other_term(direction: TermDirection, current: int, longest: int) -> str:
    """The refusal of a comparison with no term to price beside the current one."""
    if direction == "longer":
        return (
            f"{current} months is already the longest term the option allows ({longest}); tell "
            "the person in one line"
        )
    return (
        f"{current} months is already the shortest term the analyzer prices; tell the person "
        "in one line"
    )


def _all_above_ceiling(ceiling: Decimal | None, nearest: int) -> str:
    """The refusal of a shorter-term comparison whose every compared term passes the ceiling by
    more than a near miss. It names the nearest of them, the longest: the terms between it and
    the current one are not priced, so the refusal says nothing about them."""
    assert ceiling is not None, "only the ceiling leaves out a shorter term the engine prices"
    return (
        f"at {nearest} months, the nearest shorter term the comparison prices, the payment today "
        f"is already above the ceiling of {ceiling}; tell the person in one line, naming that "
        "term and not every shorter term, and in a second line that to shorten they can write "
        "you a higher ceiling or a smaller loan amount. Word it as what they can write, never as "
        "something to agree to"
    )


def _saved_as(
    reading: Reading, offer: AwaitingOffer, check: LoanCheck
) -> tuple[Reading, str, int, int | None, str]:
    """The arguments of _priced_reading for a reading of an awaiting offer. An offer is saved for
    the check's term. A lender that answered yes for another term than the one it quoted allows
    both, so the offer is saved as one that leaves its term open up to the longer of the two."""
    term = offer.term_months if check.term_months is None else check.term_months
    longest = offer.max_term_months
    if longest is None and term != offer.term_months:
        longest = max(term, offer.term_months)
    elif longest is not None and longest < term:
        longest = term
    return reading, offer.lender, term, longest, offer.id


def _quoted(offer: AwaitingOffer) -> str:
    """What the lender quoted, for a refusal the model reads."""
    if offer.max_term_months is None:
        return f"{offer.amount} over {offer.term_months} months"
    return f"{offer.amount} over up to {offer.max_term_months} months"


def _asked(amount: Decimal, term_months: int | None) -> str:
    """The check's loan amount and term, for a refusal the model reads."""
    return f"{amount}" if term_months is None else f"{amount} over {term_months} months"


def _require_term(term_months: int, loan: LoanRequest) -> None:
    shortest = min_term(loan)
    longest = max_term(loan)
    if not shortest <= term_months <= longest:
        raise ToolError(
            f"term_months must be between {shortest} and {longest}, the terms the analyzer "
            f"prices for this loan, not {term_months}; ask the person for a term in that range"
        )


def _as_the_checks_loan(
    loans: Sequence[Mapping[str, object]], requested: LoanRequest
) -> Sequence[Mapping[str, object]]:
    """The loans as the engine prices them for the check: every track of a mortgage check is
    marked a mortgage track, so each price of it, at any term, takes a mortgage's limits. A
    consumer loan's tracks stay as given, the engine's default."""
    if not requested.mortgage:
        return loans
    return [
        {
            **loan,
            "tracks": [
                {**track, "mortgage": True}
                for track in cast(list[Mapping[str, object]], loan["tracks"])
            ],
        }
        for loan in loans
    ]


def _known_fields(check: Check, finances: Finances) -> dict[str, object]:
    """The question fields already answered: by the check, or by the person's finances."""
    if isinstance(check, MortgageFolder):
        return {}
    assert isinstance(check, BorrowingCheck)
    known: dict[str, object] = {
        name: value for name, value in asdict(finances).items() if value is not None
    }
    if isinstance(check, LoanCheck):
        known["amount"] = check.loan.amount
        if check.loan.purpose is not None:
            known["purpose"] = check.loan.purpose
    if isinstance(check, RollingCheck):
        known["amount"] = check.plan.borrowed
        known["own_capital"] = check.plan.own_capital
        if check.purpose is not None:
            known["purpose"] = check.purpose
    if check.payment_ceiling is not None:
        known["payment_ceiling"] = check.payment_ceiling
    return known


def _fits(option: Option, ceiling: Decimal) -> bool:
    """Whether the option's highest payment in today's calculation stays within the ceiling.
    The worst period of history informs the person and decides nothing. A balloon is paid once at
    the end, so the test reads the recurring payment only."""
    return within_ceiling(option.summary.peak_payment, ceiling)


# The person reads Hebrew only, while the instructions and the tools' results the model reads name
# tools and fields in English, and such a word can slip into text the person sees.
ENGLISH_WORD = re.compile(r"[A-Za-z]{2,}")


def fitting_options(options: Iterable[Option], ceiling: Decimal | None) -> list[Option]:
    """The options that fit the ceiling, all of them without one, cheapest in total first."""
    return sorted(
        (option for option in options if ceiling is None or _fits(option, ceiling)),
        key=lambda option: option.summary.total_paid,
    )


def _why(
    preferred: Option,
    options: Sequence[Option],
    ceiling: Decimal | None,
    person_choice: str | None,
    only_option: bool,
) -> str:
    """The card's reason for the preferred option: the rule that chose it, then the sum due at
    the end of a balloon, which no monthly payment shows."""
    rule = _rule_sentence(preferred, options, ceiling, person_choice, only_option)
    balloon_due = preferred.summary.balloon_due
    if balloon_due is None:
        return rule
    return f"{rule} {_WHY_END_SUM.format(balloon_due=shekels_text(shekels(balloon_due)))}"


def _rule_sentence(
    preferred: Option,
    options: Sequence[Option],
    ceiling: Decimal | None,
    person_choice: str | None,
    only_option: bool,
) -> str:
    if person_choice is not None:
        return _WHY_CHOSEN.format(words=person_choice)
    fits = ceiling is None or _fits(preferred, ceiling)
    if only_option:
        if ceiling is None:
            return WHY_ONLY
        return f"{WHY_ONLY} {_WHY_ONLY_FITS if fits else _WHY_ONLY_ABOVE}"
    if not fits:
        return _WHY_NONE_FITS
    if ceiling is None:
        return WHY_CHEAPEST
    if len(fitting_options(options, ceiling)) == 1:
        return _WHY_ONE_FITS
    return _WHY_CHEAPEST_FITTING


def figures_text(option: Option) -> str:
    """The option's term and figures as they stand now, amounts to the shekel, so a reply about
    a recommendation never quotes figures from before a term change."""
    (term,) = set(_terms(option))
    return _inline({"term_months": term, **_money_figures(option)})


_AGAINST_MARKET: dict[RateAgainstMarket, str] = {
    "above": "above",
    "similar": "similar to",
    "below": "below",
}


def track_text(option: Option) -> str:
    """The option's single track in the words the model reads: its rate and its linkage. A rate
    fixed only until a change date is called changing, as the page calls it, so the model
    counts it with no fixed-rate track."""
    (track,) = cast(list[Mapping[str, object]], option.loan["tracks"])
    if track["rate_kind"] == "prime":
        rate = f"prime + {track['prime_spread']}"
    elif "rate_changes_after_months" in track:
        rate = f"changing, {track['annual_rate']} until it changes"
    else:
        rate = f"fixed {track['annual_rate']}"
    return f"{rate}, {'linked' if track['cpi_linked'] else 'not linked'}"


def _require_open_tracks(names: Sequence[str], known: Sequence[str]) -> None:
    """Raises ToolError unless each of names is the name of exactly one of a folder's open
    tracks, whose names are known."""
    unknown = [name for name in names if list(known).count(name) != 1]
    if unknown:
        raise ToolError(
            f"no single open track is named {', '.join(unknown)}; the open tracks are "
            f"{', '.join(known) or 'none'}. Pass names exactly as the tracks line writes them"
        )


async def open_tracks(check: MortgageFolder, deps: ToolDeps) -> list[tuple[str, Option]]:
    """The open tracks of check, a mortgage folder, in their plan's order: each track's
    name as the bank gives it, or "unnamed" when the person's text left it out, with the existing
    loan its own check holds through every correction of it. A track whose check is archived or
    deleted is no part of the mortgage and is left out."""
    tracks = []
    for name, track_id in await _loaded_tracks(check, deps, archived=False):
        (held,) = [option for option in await deps.options.list(track_id) if option.existing]
        tracks.append((name, held))
    return await _set_against_entered_margin(tracks, deps)


def _awaits_prime_margin(held: Option) -> bool:
    """Whether held is an unlinked prime track at one rate that the engine priced against no
    average: the track it sets against the entered average margin once one is entered."""
    (track,) = cast(list[Mapping[str, object]], held.loan["tracks"])
    price = held.summary.price
    return (
        track["rate_kind"] == "prime"
        and not track["cpi_linked"]
        and "rate_changes_after_months" not in track
        and price is not None
        and price.against_market is None
    )


async def _set_against_entered_margin(
    tracks: list[tuple[str, Option]], deps: ToolDeps
) -> list[tuple[str, Option]]:
    """A folder's tracks with each prime track that was loaded before an average margin was
    entered priced again, once a margin is: its check keeps the new price, as it keeps one a
    new term brings, so the engine prices the track again one time only."""
    if not any(_awaits_prime_margin(held) for _, held in tracks):
        return tracks
    if (await deps.engine.market_series(1)).mortgage_prime_margin is None:
        return tracks
    priced = []
    for name, held in tracks:
        if _awaits_prime_margin(held):
            simulation = await deps.engine.simulate(held.loan)
            held = replace(held, summary=simulation.figures)
            await deps.options.replace(held)
            await deps.sink.emit(
                held.check_id, OPTION_SAVED, {**_option_data(held), "result": simulation.structured}
            )
        priced.append((name, held))
    return priced


def _refinance_clause(row: Mapping[str, object]) -> str:
    """A repriced track's row as the model reads it. A track whose rate changes gives its
    figures up to the change, and says its difference stops there."""
    rates = (
        f"{row['name']}: rate_today {row['rate_today']}%, average {row['average']}% as of "
        f"{cast(str, row['average_month'])[:7]}, first_payment {row['first_payment']}, "
        f"first_payment_at_average {row['first_payment_at_average']}, "
    )
    if "rate_changes_month" in row:
        return rates + (
            f"paid_until_change {row['paid_until_change']}, at average "
            f"{row['paid_until_change_at_average']}, balance_at_change "
            f"{row['balance_at_change']}, at average {row['balance_at_change_at_average']}, "
            f"difference {row['difference']} up to its rate change in "
            f"{cast(str, row['rate_changes_month'])[:7]}, the rate after it unknown"
        )
    return rates + (
        f"total_paid {row['total_paid']}, total_paid_at_average {row['total_paid_at_average']}, "
        f"difference {row['difference']}"
    )


# What a row holds for the model's clause and the table's totals, and the table does not show.
_OFF_THE_TABLE = frozenset(
    {
        "total_paid",
        "total_paid_at_average",
        "payment_change",
        "paid_until_change",
        "paid_until_change_at_average",
        "balance_at_change",
        "balance_at_change_at_average",
    }
)


def _table_row(row: Mapping[str, object]) -> dict[str, object]:
    """A row as the table shows it: the sums behind a difference stay with the model's clause,
    since the table gives the difference, and the exact change in the payment with the table's
    totals."""
    return {key: value for key, value in row.items() if key not in _OFF_THE_TABLE}


def _month_after(day: date, months: int) -> date:
    """The first day of the month that falls months after day's month."""
    index = day.year * 12 + day.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def _at_average(track: Mapping[str, object], price: OptionPrice) -> dict[str, str]:
    """The rate fields of track at the average its price is set against: the average rate for a
    fixed track, and for a prime track its margin less the gap between its rate today and the
    average, which is the average margin."""
    assert price.market_rate is not None, "a compared rate has its average"
    if track["rate_kind"] == "prime":
        margin = Decimal(cast(str, track["prime_spread"])) - (price.rate_today - price.market_rate)
        return {"prime_spread": str(margin)}
    return {"annual_rate": str(price.market_rate)}


async def track_statements(
    check: MortgageFolder, deps: ToolDeps, *, archived: bool
) -> list[tuple[str, str]]:
    """Each track of check, a mortgage folder, by name with its own lines of the message the
    person pasted, which its check stores as its opening message; in the plan's order, the tracks
    whose checks are archived only when asked for."""
    statements = []
    for name, track_id in await _loaded_tracks(check, deps, archived=archived):
        (opening, *_) = await deps.sink.all_of(track_id, MESSAGE_USER)
        statements.append((name, cast(str, opening["text"])))
    return statements


async def _loaded_tracks(
    check: MortgageFolder, deps: ToolDeps, *, archived: bool
) -> list[tuple[str, str]]:
    """The name and check id of each track of the plan check holds, check being a mortgage
    folder, in the plan's order; a track with no name is "unnamed". The tracks whose checks are
    archived come only when asked for."""
    plan = await deps.plans.of_folder(check.id)
    if plan is None:
        return []
    shown = {
        each.id
        for each in await deps.checks.list(check.user_id)
        if archived or each.archived_at is None
    }
    return [
        ("unnamed" if track.name is None else track.name, track.check_id)
        for track in plan.tracks
        if track.check_id in shown
    ]


def tracks_total(held: Iterable[Option]) -> str:
    """The balance, first payment and total paid of tracks, as plan_totals adds them, each to
    the shekel as the person reads it in the checks list."""
    totals = plan_totals(held)
    return (
        f"balance {shekels(totals.balance)}, first_payment {shekels(totals.first_payment)}, "
        f"total_paid {shekels(totals.total_paid)}"
    )


def price_text(option: Option) -> str:
    """What the option costs over its principal at today's terms and, when the engine priced its
    rate, the rate today against the market, so the model states the price without computing
    it. A linked rate is on top of the CPI, so a consumer loan's is not set against the unlinked
    average, and a mortgage's is set against the average of linked mortgage tracks."""
    tracks = cast(list[Mapping[str, object]], option.loan["tracks"])
    linked = any(track["cpi_linked"] for track in tracks)
    cost = f"interest_cost {shekels(option.interest_cost)} on {shekels(option.principal)}"
    if linked:
        cost += ", the CPI's rise included"
    price = option.summary.price
    if price is None:
        return cost
    mortgage = is_mortgage(option)
    rate = f"rate_today {price.rate_today}%" + (" on top of the CPI" if linked else "")
    if price.against_market is None:
        rate += (
            ", with no comparison made here for this mortgage track"
            if mortgage
            else ", not comparable with the unlinked average"
        )
    elif mortgage and tracks[0]["rate_kind"] == "prime":
        assert price.market_rate_month is not None, "a compared rate has its average"
        margin = Decimal(_at_average(tracks[0], price)["prime_spread"])
        rate += (
            f", {_AGAINST_MARKET[price.against_market]} the average on mortgage prime tracks of "
            f"prime {margin:+}%, which is {price.market_rate}% today, as of "
            f"{price.market_rate_month:%Y-%m}"
        )
    else:
        assert price.market_rate_month is not None, "a compared rate has its average"
        kind = "mortgage tracks of this kind" if mortgage else "consumer loans"
        rate += (
            f", {_AGAINST_MARKET[price.against_market]} the average bank rate on {kind} of "
            f"{price.market_rate}% as of {price.market_rate_month:%Y-%m}"
        )
    return f"{cost}; {rate}"


def _inline(values: Mapping[str, object]) -> str:
    """Several values on one line of a summary, as "key value" pairs."""
    return ", ".join(f"{key} {_summary_value(value)}" for key, value in values.items())


def _shorter_term_step(shorter: _ShorterTerm) -> str:
    """The instruction a recommendation's result gives the model for a shorter term that fits
    the ceiling or passes it by a near miss."""
    fit = (
        f"the preferred option also fits the ceiling at {shorter.term_months} months"
        if shorter.above is None
        else f"at {shorter.term_months} months the preferred option passes the ceiling by only "
        f"{shorter.above}"
    )
    return (
        f"{fit}, with a highest monthly payment of {shorter.peak_payment} and "
        f"{shorter.saving} less in total than at {shorter.from_term_months} months. After your "
        f"reply the screen shows a term card for {shorter.term_months} months that states these "
        "figures, so the person confirms the shorter term there or keeps theirs: call no "
        "ask_term for it, and the reply says nothing of them. Once they confirm, it is simply "
        "the check's term: never call it shorter or cheaper, or say the option 'also' fits at it"
    )


def ceiling_margin(payment: Decimal, ceiling: Decimal) -> str:
    """How far a highest recurring payment in today's calculation is below the ceiling, in
    shekels and as a share of the ceiling."""
    margin = ceiling - payment
    share = (margin / ceiling * 100).quantize(Decimal(1), ROUND_HALF_UP)
    return f"{margin.quantize(Decimal(1), ROUND_HALF_UP)} ({share}%)"


def english_words(text: str, people_said: Iterable[str]) -> list[str]:
    """The English words of text the person reads, other than words the person wrote themselves,
    such as a lender's name, sorted and each once."""
    theirs = {word for said in people_said for word in ENGLISH_WORD.findall(said)}
    return sorted(set(ENGLISH_WORD.findall(text)) - theirs)


def _require_hebrew(argument: str, text: object) -> None:
    """Refuses text the person sees when it has an English word; None is an omitted argument."""
    if text is None:
        return
    assert isinstance(text, str)
    word = ENGLISH_WORD.search(text)
    if word is not None:
        raise ToolError(
            f"{argument} has the English word {word.group()!r}, and the person reads Hebrew only; "
            "write it entirely in Hebrew, never naming a tool or a field, and spell a name in "
            "Hebrew letters"
        )


def principal_of(loan: Mapping[str, object]) -> Decimal:
    """The loan's total principal; raises ToolError when a track's principal is neither a string
    nor an integer, since a binary float cannot carry money exactly."""
    tracks = loan["tracks"]
    assert isinstance(tracks, list)
    total = Decimal(0)
    for index, track in enumerate(tracks):
        assert isinstance(track, Mapping)
        value = track["principal"]
        if isinstance(value, bool) or not isinstance(value, str | int):
            raise ToolError(
                f'loan.tracks[{index}].principal must be a decimal string such as "80000", '
                f"not {value!r}"
            )
        total += Decimal(value)
    return total


def goal_argument(purpose: str | None) -> str | None:
    """The goal trimmed, None when the person named none; one that is blank or longer than
    PURPOSE_MAX_LENGTH is refused."""
    if purpose is None:
        return None
    goal = purpose.strip()
    if not goal:
        raise ToolError("purpose is empty; omit it when the person named no purpose")
    if len(goal) > PURPOSE_MAX_LENGTH:
        raise ToolError(
            f"purpose is longer than {PURPOSE_MAX_LENGTH} characters; shorten it to a "
            "word or two of the person's, or omit it"
        )
    return goal


def ceiling_argument(amount: object) -> Decimal:
    ceiling = decimal_argument("payment_ceiling", amount)
    if ceiling <= 0:
        raise ToolError(
            "payment_ceiling must be greater than zero; a person who can pay nothing a month "
            "cannot take a loan, so tell them so"
        )
    return ceiling


def _offer_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ToolError(
            f"offer_date must be an ISO date such as 2026-10-20, not {value!r}"
        ) from None


# Below these shares of the larger figure a difference is not worth a reason: a monthly payment
# a few shekels apart is not mentioned, and a total a little apart is "slightly" cheaper.
NEGLIGIBLE_PAYMENT_SHARE = Decimal("0.02")
SLIGHT_TOTAL_SHARE = Decimal("0.03")


def _same_option(existing: Option, option: Option) -> bool:
    """Two lenders may quote the same terms, so the lender tells options apart, except that a
    name one letter away from the saved one is the same lender misspelled."""

    def terms(of: Option) -> tuple[object, ...]:
        return (of.source, of.offer_date, of.max_term_months, of.summary)

    return terms(existing) == terms(option) and _same_lender(existing.lender, option.lender)


def _same_lender(saved: str | None, given: str | None) -> bool:
    if saved is None or given is None:
        return saved == given
    return _one_edit_apart(saved.strip(), given.strip())


def _one_edit_apart(a: str, b: str) -> bool:
    """Whether the two names are equal or differ by one letter added, removed or replaced."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    for index, (left, right) in enumerate(zip(a, b, strict=False)):
        if left != right:
            skip = 0 if len(a) == len(b) else 1
            return a[index + 1 - skip :] == b[index + 1 :]
    return True


def _at_amount(track: Mapping[str, object], amount: Decimal) -> dict[str, object]:
    """The track borrowing amount: a balloon on the whole principal follows it, and any other
    balloon keeps its sum."""
    moved = {**track, "principal": str(amount)}
    if whole_balloon(track):
        moved["balloon_amount"] = str(amount)
    return moved


def _has_balloon_or_grace(track: Mapping[str, object]) -> bool:
    """Whether a reading of equal payments from the first month would misprice the track."""
    return track["method"] == "balloon" or grace_months_of(track) > 0


def structure_text(track: Mapping[str, object]) -> str | None:
    """The track's balloon or grace period in the words the model reads; None with neither."""
    if whole_balloon(track):
        return "balloon of the whole loan at the end"
    if track["method"] == "balloon":
        return f"balloon of {track['balloon_amount']} at the end"
    grace = grace_months_of(track)
    return f"grace period of {grace} months of interest alone" if grace > 0 else None


def _longest_grace(offer: AwaitingOffer) -> int:
    return max(grace_months_of(reading.track) for reading in offer.readings)


def _dropped_awaiting(offer: AwaitingOffer, grace_months: int | None) -> DroppedOffer:
    return DroppedOffer(
        id=offer.id,
        lender=offer.lender,
        amount=offer.amount,
        term_months=offer.term_months,
        max_term_months=offer.max_term_months,
        grace_months=grace_months,
    )


def dropped_option(offer: Option, track: Mapping[str, object]) -> DroppedOffer:
    """The saved offer, whose one track is track, as one its grace period takes out."""
    assert offer.lender is not None, "a real offer always names its lender"
    return DroppedOffer(
        id=offer.id,
        lender=offer.lender,
        amount=offer.principal,
        term_months=cast(int, track["term_months"]),
        max_term_months=offer.max_term_months,
        grace_months=grace_months_of(track),
    )


def dropped_text(dropped: Sequence[DroppedOffer], term_months: int, *, back: str) -> str:
    """The offers a grace period took out at the new term, as the model reads them; back says
    when the person may enter such an offer again."""
    left = ", ".join(
        f"{offer.id} ({offer.lender}, grace period of {offer.grace_months} months)"
        for offer in dropped
    )
    return (
        f"{left}, at the check's term of {term_months} months: {_OFFERS_DROPPED.format(back=back)}"
    )


def _same_rate(a: Mapping[str, object], b: Mapping[str, object]) -> bool:
    """Whether two tracks have the same kind and rate, whatever their principal and term."""

    def rate_of(track: Mapping[str, object]) -> tuple[object, ...]:
        rate = track["prime_spread"] if track["rate_kind"] == "prime" else track["annual_rate"]
        return (track["rate_kind"], bool(track["cpi_linked"]), Decimal(str(rate)))

    return rate_of(a) == rate_of(b)


def _terms(option: Option) -> list[object]:
    return [
        track["term_months"] for track in cast(list[Mapping[str, object]], option.loan["tracks"])
    ]


def _comparison(option: Option, other: Option) -> str:
    """How this option's first payment and total differ from another option's, each classed by
    how it should weigh in the person's reading: a negligible payment gap is not mentioned; a
    slight total gap is said with "במקצת", since the total still decides; a clear gap plainly."""
    mine, theirs = option.summary, other.summary
    payment = _gap(mine.lasting_payment, theirs.lasting_payment, NEGLIGIBLE_PAYMENT_SHARE, "זניח")
    total = _gap(mine.total_paid, theirs.total_paid, SLIGHT_TOTAL_SHARE, "במקצת")
    return f"against option {other.id}: first_payment {payment}, total_paid {total}"


def _gap(mine: Decimal, theirs: Decimal, share: Decimal, small: str) -> str:
    """The gap with its direction and class. The words are Hebrew, since the model quotes them
    in the person's reply."""
    gap = mine - theirs
    if gap == 0:
        return f"שווה ({small})"
    direction = "נמוך" if gap < 0 else "גבוה"
    return f"{abs(gap).quantize(Decimal(1))} {direction} ({_weight(mine, theirs, share, small)})"


def _weight(mine: Decimal, theirs: Decimal, share: Decimal, small: str) -> str:
    """Small below the share of the larger figure, clear otherwise."""
    return small if abs(mine - theirs) < share * max(mine, theirs) else "ברור"


# How a reply explains the option it calls preferred on a scenario.
SCENARIO_REASON = (
    "slightly when the gap is במקצת, and why, from the effect stated here alone, with both yearly "
    "figures when it gives two; give no other reason. The screen offers the next simulation itself."
)


@dataclass(frozen=True)
class ShownScenario:
    """A scenario table on the person's screen, as the model reads it. The figures stay off the
    model's result: the table shows them, and a model that has them recites them."""

    where: str
    """The scenario and where its table is."""
    priced: Sequence[tuple[Option, ScenarioFigures, ScenarioFigures]]
    """Each option with its figures on the scenario and in today's calculation."""
    rows: Sequence[Mapping[str, object]]
    """The table's rows, in the order of priced."""

    @property
    def _cheapest(self) -> tuple[Option, ScenarioFigures, ScenarioFigures]:
        return min(self.priced, key=lambda row: row[1].total_paid)

    @property
    def cheapest(self) -> Option:
        return self._cheapest[0]

    def of_part(self, part: Part) -> "ShownScenario":
        """The table's options of one part of a rolling check, whose parts never compete."""
        kept = [
            (priced, row)
            for priced, row in zip(self.priced, self.rows, strict=True)
            if part_of(priced[0]) == part
        ]
        return replace(self, priced=[each for each, _ in kept], rows=[row for _, row in kept])

    def leader(self, preferred_id: str | None) -> str:
        """The cheapest option on the scenario and what moves its total; preferred_id is the
        option the recommendation prefers today."""
        cheapest, on, today = self._cheapest
        examples = (
            " The rows are examples, not offers the person received: write הדוגמא, never ההצעה."
            if cheapest.source == "example"
            else ""
        )
        still = (
            " It is the option the recommendation prefers today: write עדיין מועדפת."
            if preferred_id == cheapest.id
            else ""
        )
        return (
            f"The cheapest on the scenario: {scenario_outcome(self.rows)}. Its track: "
            f"{track_text(cheapest)}. {_scenario_effect(cheapest, on, today)}.{examples}{still}"
        )


def scenario_outcome(rows: Sequence[Mapping[str, object]]) -> str:
    """The option a scenario table's rows find cheapest in total, the earliest on a tie, and the
    class of its lead over the next one, as SLIGHT_TOTAL_SHARE classes a gap between saved
    options."""
    ranked = sorted(rows, key=_scenario_total)
    cheapest = ranked[0]
    outcome = f"{cheapest['option_id']} ({_row_name(cheapest)})"
    if len(ranked) == 1:
        return outcome
    following = ranked[1]
    weight = _weight(
        _scenario_total(cheapest), _scenario_total(following), SLIGHT_TOTAL_SHARE, "במקצת"
    )
    return (
        f"{outcome}, ahead of {following['option_id']} ({_row_name(following)}) by a {weight} gap"
    )


def _scenario_effect(option: Option, on: ScenarioFigures, today: ScenarioFigures) -> str:
    """How the scenario moves the option's total against today's calculation and which movement
    does it: the CPI moves a linked track and prime a prime track, each set against the figure
    today's calculation assumes, so the model states the cause without working it out."""
    (track,) = cast(list[Mapping[str, object]], option.loan["tracks"])

    def against_today(scenario: Decimal, assumed: Decimal, unit: str) -> str:
        if scenario == assumed:
            return f"{scenario}{unit} a year on the scenario, as in today's calculation"
        return f"{scenario}{unit} a year on the scenario against {assumed}{unit} in today's"

    causes = []
    if track["cpi_linked"]:
        movement = against_today(on.cpi_per_year, today.cpi_per_year, "%")
        causes.append(f"it is linked to the CPI, which rises {movement}")
    if track["rate_kind"] == "prime":
        movement = against_today(on.prime_per_year, today.prime_per_year, " points")
        causes.append(f"its rate follows prime, which moves {movement}")
    if not causes:
        return (
            "Its rate is fixed and it is not linked, so neither the CPI nor prime moves it, and "
            "it costs the same as in today's calculation"
        )
    if on.total_paid == today.total_paid:
        cost = "the same as"
    else:
        cost = "less than" if on.total_paid < today.total_paid else "more than"
    return f"On the scenario it costs {cost} in today's calculation: {' and '.join(causes)}"


def _scenario_total(row: Mapping[str, object]) -> Decimal:
    return Decimal(cast(Mapping[str, str], row["scenario"])["total_paid"])


def _row_name(row: Mapping[str, object]) -> str:
    """The lender of a real offer's row; an example's row has none."""
    lender = row["lender"]
    return "example" if lender is None else str(lender)


def _option_data(option: Option) -> dict[str, object]:
    return {
        "option_id": option.id,
        "loan": option.loan,
        "source": option.source,
        "lender": option.lender,
        "offer_date": _json_value(option.offer_date),
        "max_term_months": option.max_term_months,
        "figures": option.summary.to_json(),
        "existing": option.existing,
    }


# The figures history holds for a loan whose payment moves: its worst period and the range of its
# total across all periods.
_WORST_CASE_FIGURES = (
    "worst_peak_payment",
    "worst_start",
    "worst_end",
    "total_paid_low",
    "total_paid_high",
)


def is_mortgage(option: Option) -> bool:
    """Whether the option's track is a mortgage track. A track that does not say is a consumer
    loan's, by the engine's default: _as_the_checks_loan marks a mortgage check's tracks alone."""
    (track,) = cast(list[Mapping[str, object]], option.loan["tracks"])
    return "mortgage" in track and track["mortgage"] is True


# What the model reads in place of a mortgage track's worst period.
NO_WORST_CASE = "none: a mortgage track is not priced over past periods, so name no worst case"


def grace_note(option: Option) -> str:
    """The words that mark a grace option's first payment as interest alone, for the model."""
    (track,) = cast(list[Mapping[str, object]], option.loan["tracks"])
    return f"(interest only for the first {track['grace_months']} months)"


def _money_figures(option: Option) -> dict[str, object]:
    """The option's figures but its price, with every amount rounded to the shekel, as the person
    reads them; those figures' amounts are all money, while the price holds rates. A payment
    that never changes has no worst period in history, and a mortgage track is priced with
    none: in place of the empty _WORST_CASE_FIGURES the result says which, so the model has no
    period to write about. The payment after a grace period appears only for a track with one;
    its first payment is then marked as interest alone, and it is never said to be unchanging.
    The figures up to a rate change appear only for a track whose rate changes."""
    figures = asdict(option.summary)
    del figures["price"]
    del figures["until_change"]
    grace = option.summary.payment_after_grace is not None
    if not grace:
        del figures["payment_after_grace"]
    unpriced = option.summary.worst_peak_payment is None
    told: dict[str, object] = {}
    for key, value in figures.items():
        if unpriced and key in _WORST_CASE_FIGURES:
            if is_mortgage(option):
                told["worst_case"] = NO_WORST_CASE
            elif not grace:
                told["payment_changes"] = "never"
        else:
            told[key] = shekels(value) if isinstance(value, Decimal) else value
    if grace:
        told["first_payment"] = f"{told['first_payment']} {grace_note(option)}"
    change = option.summary.until_change
    if change is not None:
        told["until_change"] = {
            "months": change.months,
            "paid": shekels(change.paid),
            "balance": shekels(change.balance),
        }
    return told


def _json_ready(values: Mapping[str, object]) -> dict[str, object]:
    return {key: _json_value(value) for key, value in values.items()}


def _excerpt_of(described: Mapping[str, object]) -> str:
    excerpt = described["excerpt"]
    assert isinstance(excerpt, str)
    return excerpt


def _json_value(value: object) -> object:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, tuple):
        return list(value)
    return value


def finances_figures(finances: Finances) -> dict[str, object]:
    """Each figure of the finances, or "not told", and the figures still missing."""
    missing = finances.missing()
    return {
        **{
            name: "not told" if value is None else value for name, value in asdict(finances).items()
        },
        "missing": ", ".join(missing) if missing else "none",
    }


def summary(values: Mapping[str, object]) -> str:
    return "\n".join(f"{key}: {_summary_value(value)}" for key, value in values.items())


def _summary_value(value: object) -> str:
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(_json_value(value))


def _scenario_row(option: Option, on: ScenarioFigures, today: ScenarioFigures) -> dict[str, object]:
    """An option as the scenario table shows it: the option's own fields its card names it by,
    its figures on the scenario, and its highest payment and total in today's calculation."""
    return {
        "option_id": option.id,
        "source": option.source,
        "lender": option.lender,
        "offer_date": None if option.offer_date is None else option.offer_date.isoformat(),
        "loan": option.loan,
        "scenario": {
            "first_payment": str(on.first_payment),
            "max_payment": str(on.max_payment),
            "total_paid": str(on.total_paid),
        },
        "today": {"max_payment": str(today.max_payment), "total_paid": str(today.total_paid)},
    }


async def holds_option(deps: ToolDeps, check_id: str) -> bool:
    """The check holds an option (an example or a real offer) or an offer awaiting its lender."""
    if await deps.options.list(check_id):
        return True
    return bool(await deps.awaiting.list(check_id))


async def holds_recommendation(deps: ToolDeps, check: Check) -> bool:
    """The check holds a recommendation of its kind."""
    if isinstance(check, RollingCheck):
        return await deps.rolling_recommendations.latest(check.id) is not None
    return await deps.recommendations.latest(check.id) is not None


async def scenario_offer_next(sink: EventSink, check_id: str) -> ScenarioMovement | None:
    """The movement, prime first, that no scenario table since the latest saved option named;
    None before any table, or once both were named."""
    shown = await sink.since(check_id, SCENARIO_SHOWN, OPTION_SAVED)
    if not shown:
        return None
    named = {key.split("_", 1)[0] for table in shown for key in cast(list[str], table["named"])}
    return next((movement for movement in _SCENARIO_MOVEMENTS if movement not in named), None)
