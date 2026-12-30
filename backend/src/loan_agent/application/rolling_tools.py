"""The tools of a rolling check: each of its two parts, a regular loan and a balloon of fixed
amounts for the plan's months, has its offers saved, read and settled as a loan check's are.

- PartTools: OfferTools on one part. It works on the part's amount and the plan's months, sees
  the part's own options and awaiting offers alone, and withdraws the rolling recommendation
  whenever the part's options change
- PartChange: what a changed plan does to one part, priced before anything is written
- RollingTools: tells the part a call is for and hands the call to that part's tools; saves the
  plan, a changed plan with its offers priced again or waiting on their lenders, the payment
  ceiling, and the example of each part that no lender has offered yet
- RollingTools.open_plan: set_plan for a plan whose figures the model collected in the chat
- collecting_plan: whether a check's turns collect those figures
- RollingTools.recommendation_due and recommend: code's recommendation of one offer per part, the
  pair cheapest in total of those whose two payments together fit the ceiling. A part with no
  offer lends its example's payment to the sum. The offer the person picks for a part with
  choose_option stays preferred until the plan changes, while the check holds it and the picks'
  payments fit the ceiling
- RollingTools.answer_offer_amount, update_finances and show_scenario: a lender's answer told in
  words, the ceiling derived from the finances, and one scenario table read part by part
- awaiting_part: the part an awaiting offer is for
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from itertools import product
from typing import cast

from loan_agent.application.check_tools import (
    CHEAPEST_IN_TOTAL,
    OFFERS_AWAIT_THE_TERM,
    PREFERRED_UNCHANGED,
    RECOMMENDED_NEXT,
    SCENARIO_REASON,
    WHY_CHEAPEST,
    WHY_ONLY,
    CheckTools,
    DroppedOffer,
    OfferTools,
    PricedOptions,
    PricedReading,
    ToolDeps,
    ceiling_argument,
    ceiling_margin,
    choice_above_ceiling,
    dropped_option,
    dropped_text,
    figures_text,
    fitting_options,
    goal_argument,
    option_names,
    price_text,
    principal_of,
    quoted_choice,
    summary,
)
from loan_agent.application.tool_arguments import ToolError, decimal_argument
from loan_agent.domain.models import (
    PARTS,
    ROLLING_YEARS,
    AwaitingOffer,
    Check,
    LoanCheck,
    NewCheck,
    Option,
    Part,
    PartChoice,
    Reading,
    ReadingKind,
    RollingCheck,
    RollingPlan,
    RollingPlanError,
    RollingRecommendation,
    TypeWord,
    grace_months_of,
    part_of,
    part_of_track,
    shekels,
    within_ceiling_together,
)
from loan_agent.ports.engine import EngineError, Simulation
from loan_agent.ports.events import (
    OPTION_SAVED,
    ROLLING_COLLECTING,
    ROLLING_RECOMMENDED,
    ROLLING_SET,
    EventSink,
)

# open_plan's result. The runner's fixed reply follows it, so the model writes nothing.
PLAN_OPENED = (
    "The plan is saved with an example at the market's average for each of its two loans, and the "
    "check is a rolling check from here on. The screen shows them and the reply below."
)

# A changed plan keeps an offer in the comparison at an amount its lender did not quote, though
# never past the longest term the lender stated.
_OFFERS_REPRICED = (
    "these real offers were priced again at the changed plan's amounts and months, each at its own "
    "rate, though their lenders quoted other ones: say so in one sentence, and that each lender "
    f"should confirm the new amount; {RECOMMENDED_NEXT}"
)

# The rule recommend applies, as its result names it to the model.
_PAIR_RULE = (
    "the rule: the pair of one offer per part that is cheapest in total, of the pairs whose two "
    "highest monthly payments in today's calculation together fit the ceiling, of all pairs "
    "without a ceiling, else the pair of the lowest payments together; an offer the person picked "
    "stays its part's preferred while the payments fit the ceiling"
)
_ABOVE_CEILING = (
    "the two payments together pass the payment_ceiling by {gap}, and the card marks it: say so in "
    "one sentence with the gap, and name what the person may change: the own capital, the sale "
    "price, the price, the years or the ceiling. Suggest no figure for any of them"
)

# The card's reason for the preferred offers: a sentence per offer the person picked, one for the
# parts the rule chose for, and one for a sum above the ceiling.
_IN_EVERY_PART = "בכל חלק"
_FOR_PART: Mapping[Part, str] = {"regular": "עבור החלק הרגיל", "balloon": "עבור הבלון"}
_WHY_PICKED = "{where}, ההצעה שבחרת."
_WHY_CHEAPEST_FITTING = (
    f"{CHEAPEST_IN_TOTAL} שאיתו שני התשלומים ביחד לא עולים על ההחזר המרבי שקבעת."
)
_WHY_LOWEST_PAYMENT = "ההצעה עם ההחזר החודשי הנמוך ביותר."
_WHY_ABOVE = "שני התשלומים ביחד עולים על ההחזר המרבי שקבעת."

# One option per part, a real offer or the example of a part with none.
Pair = Mapping[Part, Option]
# The id of the offer the person picked, for each part they picked one for.
Picks = Mapping[Part, str]
# An example's loan and the engine's price of it.
PricedExample = tuple[Mapping[str, object], Simulation]


@dataclass(frozen=True)
class RepricedOffer:
    """A real offer priced again for a changed plan."""

    offer: Option
    """The offer with its loan on the changed plan."""
    price: Simulation
    quoted: Decimal
    """The amount its lender quoted, which may not be the one the changed plan asks for."""


@dataclass(frozen=True)
class PartChange:
    """What a changed plan does to one part, with every price already taken."""

    repriced: Sequence[RepricedOffer] = ()
    awaiting: Sequence[AwaitingOffer] = ()
    """The saved offers whose lender stated a longest term below the plan's months, each as it
    waits on its lender's answer."""
    old_examples: Sequence[str] = ()
    dropped: Sequence[DroppedOffer] = ()
    """The saved offers whose grace period reaches the plan's months."""
    dropped_waiting: Sequence[DroppedOffer] = ()
    """The same of the offers awaiting their lenders."""
    example: PricedExample | None = None
    """The part's example and its price, for a part left with no real offer among its options."""


@dataclass(frozen=True)
class _Ranking:
    """What a recommendation is made from."""

    offers: Mapping[Part, Sequence[Option]]
    """Each part's real offers, cheapest in total first."""
    picks: Picks
    """The picks the pair holds."""
    pair: Pair
    """Each part's preferred offer, or its example for a part with none."""

    @property
    def payment_together(self) -> Decimal:
        return _payment_together(self.pair.values())

    def choice(self, part: Part) -> PartChoice:
        """The part's alternative is the cheapest in total of its other offers, whether or not
        it fits the ceiling."""
        if not self.offers[part]:
            return PartChoice(None, None, None)
        preferred = self.pair[part].id
        others = [offer.id for offer in self.offers[part] if offer.id != preferred]
        return PartChoice(preferred, others[0] if others else None, self.picks.get(part))


async def collecting_plan(check: Check, sink: EventSink) -> bool:
    """Whether the person asked to build a rolling plan in the chat and the check is still new.
    Whatever the check becomes ends the collecting."""
    return (
        isinstance(check, NewCheck) and await sink.latest(check.id, ROLLING_COLLECTING) is not None
    )


def awaiting_part(offer: AwaitingOffer) -> Part:
    """The part an awaiting offer is for, told by its readings, which all share the repayment
    method of the part they were read for."""
    (part,) = {part_of_track(reading.track) for reading in offer.readings}
    return part


class PartTools(OfferTools):
    """The offer tools on one part of a rolling check.

    An offer quoted for more than the part's amount is priced at that amount, and one quoted for
    less waits on its lender. The part's loan and term are the plan's, and the ceiling and the
    recommendation are the whole check's, so a part has no tool that sets any of them."""

    def __init__(self, user_id: str, check_id: str, deps: ToolDeps, part: Part) -> None:
        super().__init__(user_id, check_id, deps)
        self._part = part
        self._interest_only = part == "balloon"

    async def offers(self) -> list[Option]:
        """The part's real offers, which are all at its amount and the plan's months, cheapest in
        total first."""
        check = await self._check()
        held = await self._recommendable(check, check.loan)
        return fitting_options((option for option in held if option.source == "offer"), None)

    async def example(self) -> Option:
        """The saved example of a part with no real offer."""
        (example,) = await self._options()
        assert example.source == "example", f"option {example.id} is a real offer"
        return example

    async def missing_example(self, *, beside_awaiting: bool = False) -> PricedExample | None:
        """The example the part lacks, priced and not saved; None while the part holds an option
        or, unless beside_awaiting, an awaiting offer."""
        if await self._options():
            return None
        if not beside_awaiting and await self._awaiting_offers():
            return None
        return await self.priced_example(await self._check())

    async def priced_change(self, changed: LoanCheck) -> PartChange:
        """What saving a changed plan does to this part, whose loan and term under that plan are
        changed's. Nothing is written, so an engine refusal leaves the check as it was.

        A real offer is priced again at its own rate, one of a smaller amount or of a term its
        lender did not limit included: the person changed the plan, and the reply sends them to
        confirm with the lenders. The amount its lender quoted stays on record. As on a loan's new
        term, an offer whose lender stated a longest term below the plan's months waits on its
        lender, with the term as stated and the amount as quoted, and one whose grace period reaches
        the months leaves the check. An awaiting offer keeps its quote, which the changed plan may
        cover: its card then asks only for the person's confirmation. The part's example stands in
        while it has only offers that wait."""
        current = await self._check()
        options = await self._options()
        if (current.loan.amount, current.term_months) == (changed.loan.amount, changed.term_months):
            return PartChange(example=await self.missing_example())
        months = _months(changed)
        quoted = await self._quoted_amounts()
        repriced: list[RepricedOffer] = []
        awaiting = []
        dropped = []
        for option in options:
            if option.source == "example":
                continue
            (track,) = cast(list[Mapping[str, object]], option.loan["tracks"])
            if grace_months_of(track) >= months:
                dropped.append(replace(dropped_option(option, track), amount=quoted[option.id]))
                continue
            if option.max_term_months is not None and option.max_term_months < months:
                awaiting.append(await self._awaiting_of(option, quoted[option.id]))
                continue
            at_months = replace(option, loan={"tracks": [{**track, "term_months": months}]})
            loan, simulation = await self._priced_at_amount(at_months, changed.loan)
            repriced.append(
                RepricedOffer(replace(option, loan=loan), simulation, quoted[option.id])
            )
        return PartChange(
            repriced=repriced,
            awaiting=awaiting,
            old_examples=[option.id for option in options if option.source == "example"],
            dropped=dropped,
            dropped_waiting=await self._waiting_past_term(months),
            example=None if repriced else await self.priced_example(changed),
        )

    async def save_change(self, change: PartChange) -> None:
        """Writes the change priced_change gave, once the changed plan is saved."""
        await self._remove_offers(
            [
                *change.old_examples,
                *(offer.id for offer in change.awaiting),
                *(offer.id for offer in change.dropped),
            ],
            withdraw=True,
        )
        await self._await_lenders(change.awaiting)
        await self._tell_dropped(
            change.dropped, change.dropped_waiting, _months(await self._check())
        )
        for repriced in change.repriced:
            await self._save_repriced(repriced.offer, repriced.price, repriced.quoted)
        if change.example is not None:
            await self.add_example(change.example)

    async def _quoted_amounts(self) -> dict[str, Decimal]:
        """The amount the lender of each option quoted, by option id. The option itself borrows
        the part's amount, so the quote is read from its latest option.saved event, which names
        the amount only where the two differ."""
        saved = await self._deps.sink.all_of(self._check_id, OPTION_SAVED)
        return {
            cast(str, event["option_id"]): (
                Decimal(cast(str, event["quoted_amount"]))
                if "quoted_amount" in event
                else principal_of(cast(Mapping[str, object], event["loan"]))
            )
            for event in saved
        }

    async def priced_example(self, check: LoanCheck) -> PricedExample:
        """The engine's fixed unlinked example track on check's loan and term, repaid as this part
        is, and its price."""
        try:
            suggested = await self._deps.engine.suggest(
                check.loan.amount, _months(check), mortgage=False
            )
            (track,) = [
                track
                for track in suggested
                if track["rate_kind"] == "fixed" and not track["cpi_linked"]
            ]
            if self._part == "balloon":
                track = {**track, "method": "balloon", "balloon_amount": track["principal"]}
            loan = {"tracks": [track]}
            return loan, await self._deps.engine.simulate(loan)
        except EngineError as error:
            raise ToolError(
                f"The engine refused the {self._part} part's example: {error}; nothing was saved"
            ) from None

    async def add_example(self, example: PricedExample) -> None:
        loan, simulation = example
        await self._write_options(
            await self._priced_options(
                [loan], "example", None, None, None, simulations=[simulation]
            )
        )

    def _taken_track(self, track: Mapping[str, object], amount: Decimal) -> Mapping[str, object]:
        """The track at the part's amount, or at the smaller amount its lender quoted. A balloon
        is always the whole of it."""
        quoted = decimal_argument("principal", track["principal"])
        principal = str(min(quoted, amount))
        if self._part == "regular":
            return {**track, "principal": principal}
        balloon = track.get("balloon_amount")
        if balloon is not None and decimal_argument("balloon_amount", balloon) != quoted:
            raise ToolError(
                f"balloon_amount {balloon} is not the principal of {quoted}: in a rolling check "
                f"the balloon part, a loan of {amount}, is repaid whole at the end, so an offer "
                "that repays part of it along the way is not compared; nothing was saved. Tell "
                "the person so in one sentence"
            )
        return {**track, "principal": principal, "balloon_amount": principal}

    async def _check(self) -> LoanCheck:
        check = await super()._check()
        assert isinstance(check, RollingCheck), f"check {self._check_id} is not a rolling check"
        return check.part_check(self._part)

    async def _options(self) -> list[Option]:
        return [option for option in await super()._options() if part_of(option) == self._part]

    async def _awaiting_offers(self) -> list[AwaitingOffer]:
        return [
            offer
            for offer in await super()._awaiting_offers()
            if awaiting_part(offer) == self._part
        ]

    async def _answered_offer(self, awaiting_id: str) -> AwaitingOffer:
        offer = await super()._answered_offer(awaiting_id)
        assert awaiting_part(offer) == self._part, (
            f"awaiting offer {awaiting_id} is not for the {self._part} part"
        )
        return offer

    # A rolling turn is not offered ask_offer.
    _figure_missing_step = (
        "ask the person for the offer's rate or its monthly payment, then call read_offer again"
    )

    _unread_structures = "a grace period"

    def _reads(self, track: Mapping[str, object]) -> bool:
        """A part's balloon is a balloon on the whole of it, which the balloon part's readings
        are."""
        return grace_months_of(track) == 0

    def _takes_principal(self, principal: Decimal, loan_amount: Decimal) -> bool:
        return principal <= loan_amount

    async def _priced_reading(
        self,
        reading: Reading,
        lender: str,
        term_months: int,
        max_term_months: int | None,
        awaiting_id: str | None,
    ) -> PricedReading:
        """A reading borrows what its lender quoted. A lender that quoted less lends the part's
        amount by its yes, so the larger of the two is on record as quoted."""
        priced = await super()._priced_reading(
            reading, lender, term_months, max_term_months, awaiting_id
        )
        quote = principal_of({"tracks": [reading.track]})
        quoted = {option.id: max(quote, option.principal) for option, _ in priced.options.priced}
        return replace(priced, options=replace(priced.options, quoted=quoted))

    # What a part writes is written in one save, once every price is taken.

    async def _write_options(self, options: PricedOptions) -> list[Option]:
        """A rolling recommendation holds no time to tell it older than an option, so it is
        withdrawn in the same save as a new option, and the page is told so."""
        async with self._deps.transaction():
            held = await super()._write_options(options)
            await self._remove_offers([], withdraw=True)
        return held

    async def _write_offer(self, offered: PricedOptions, awaiting: Sequence[AwaitingOffer]) -> None:
        async with self._deps.transaction():
            await super()._write_offer(offered, awaiting)

    async def _write_awaiting(self, offer: AwaitingOffer, *, identified: bool) -> None:
        async with self._deps.transaction():
            await super()._write_awaiting(offer, identified=identified)

    async def _write_readings(self, readings: Sequence[PricedReading]) -> dict[str, object]:
        async with self._deps.transaction():
            return await super()._write_readings(readings)

    async def _write_declined(
        self, declined: Sequence[AwaitingOffer], term_months: int | None
    ) -> None:
        async with self._deps.transaction():
            await super()._write_declined(declined, term_months)

    async def _withdraw_recommendation(self, removed: Sequence[str], *, changed: bool) -> bool:
        """Removes the rolling recommendation whatever it names: its sum of two payments may rest
        on an example it does not name."""
        repository = self._deps.rolling_recommendations
        if await repository.latest(self._check_id) is None:
            return False
        await repository.remove(self._check_id)
        return True


class RollingTools:
    """The tools of one person's rolling check. A call about an offer goes to the tools of the
    part its repayment method tells: a balloon is for the balloon part, any other method for the
    regular part; an offer in words is for the part the model names."""

    def __init__(self, user_id: str, check_id: str, deps: ToolDeps) -> None:
        self._user_id = user_id
        self._check_id = check_id
        self._deps = deps

    def part(self, part: Part) -> PartTools:
        return PartTools(self._user_id, self._check_id, self._deps, part)

    async def answer_offer_amount(
        self, awaiting_id: str, covers: bool, kind: ReadingKind | None
    ) -> str:
        """A lender's answer the person told in words, on an awaiting offer of either part."""
        offer = await self._awaiting_offer(awaiting_id)
        return await self.part(awaiting_part(offer)).answer_amount(awaiting_id, covers, kind)

    async def _awaiting_offer(self, awaiting_id: str) -> AwaitingOffer:
        """The awaiting offer the model names, of whichever part: either part's tools find it, and
        refuse an id the check does not hold in a rolling check's words."""
        return await self.part("regular").awaiting_offer(awaiting_id)

    async def part_of_awaiting(self, awaiting_id: str) -> PartTools:
        """The tools of the part an awaiting offer is for."""
        offer = await self._deps.awaiting.get(self._check_id, awaiting_id)
        return self.part(awaiting_part(offer))

    async def set_plan(
        self,
        price: Decimal,
        own_capital: Decimal,
        years: int,
        sale_price: Decimal,
        purpose: str | None,
    ) -> str:
        """Makes a new check a rolling one, with an example for each part. The examples are priced
        before the one save that writes the plan and them, so an engine refusal leaves the check
        new and the plan may be sent again. RollingPlanError names the amount, or years, that
        makes no plan; nothing is saved then."""
        plan = _plan_of(price, own_capital, years, sale_price)
        goal = goal_argument(purpose)
        check = await self._deps.checks.get(self._user_id, self._check_id)
        assert isinstance(check, NewCheck), f"check {self._check_id} is not new"
        rolling = check.as_rolling(plan, goal)
        examples = {
            part: await self.part(part).priced_example(rolling.part_check(part)) for part in PARTS
        }
        async with self._deps.transaction():
            data = await self._save_plan(plan, goal)
            await self._add_examples(examples)
        return summary(data)

    async def open_plan(
        self,
        price: object,
        own_capital: object,
        years: int,
        sale_price: object,
        purpose: str | None,
    ) -> str:
        """The plan of the four figures the person told in the chat, saved by set_plan as the
        opening card's is; a refusal names the figure for the model to ask for again."""
        if not isinstance(await self._deps.checks.get(self._user_id, self._check_id), NewCheck):
            raise ToolError("the check is no longer new; its plan is not opened again")
        try:
            await self.set_plan(
                decimal_argument("price", price),
                decimal_argument("own_capital", own_capital),
                years,
                decimal_argument("sale_price", sale_price),
                purpose,
            )
        except RollingPlanError as error:
            raise ToolError(
                f"{error}; nothing was saved. The figure at fault is {error.field}: tell the "
                "person why in one sentence and ask for it again"
            ) from None
        return PLAN_OPENED

    async def change_plan(
        self,
        *,
        price: object | None = None,
        own_capital: object | None = None,
        years: int | None = None,
        sale_price: object | None = None,
    ) -> str:
        """Saves the plan with the figures given in place of its own, and brings both parts to it
        as PartTools.priced_change says. Everything is priced before the one save that writes it,
        so a refusal leaves the plan, the offers and the recommendation as they were."""
        check = await self._rolling_check()
        held = check.plan
        try:
            plan = _plan_of(
                held.price if price is None else decimal_argument("price", price),
                (
                    held.own_capital
                    if own_capital is None
                    else decimal_argument("own_capital", own_capital)
                ),
                held.months // 12 if years is None else years,
                (
                    held.sale_price
                    if sale_price is None
                    else decimal_argument("sale_price", sale_price)
                ),
            )
        except RollingPlanError as error:
            raise ToolError(
                f"{error}; the plan stays as it was. Tell the person which figure does not fit "
                "and ask for another"
            ) from None
        if plan == held:
            return summary({**_plan_data(plan, check.purpose), "plan": "unchanged"})
        changed = replace(check, plan=plan)
        changes = {
            part: await self.part(part).priced_change(changed.part_check(part)) for part in PARTS
        }
        async with self._deps.transaction():
            data = {**await self._save_plan(plan, check.purpose)}
            for part, change in changes.items():
                await self.part(part).save_change(change)
        repriced = [each.offer.id for change in changes.values() for each in change.repriced]
        awaiting = [offer for change in changes.values() for offer in change.awaiting]
        dropped = [
            offer
            for change in changes.values()
            for offer in (*change.dropped, *change.dropped_waiting)
        ]
        if repriced:
            data["offers_repriced"] = f"{', '.join(repriced)}: {_OFFERS_REPRICED}"
        if awaiting:
            limits = ", ".join(
                f"{offer.id} ({offer.lender}, up to {offer.max_term_months} months)"
                for offer in awaiting
            )
            data["offers_awaiting"] = (
                f"{limits}, at the plan's {plan.months} months: {OFFERS_AWAIT_THE_TERM}"
            )
        if dropped:
            data["offers_dropped"] = dropped_text(
                dropped, plan.months, back="once the plan runs for more years"
            )
        return summary(data)

    async def set_ceiling(self, amount: object) -> str:
        """The ceiling the person states on the two payments together. The plan gives the term, so
        the ceiling decides none."""
        return summary(await self._whole().save_stated_ceiling(ceiling_argument(amount)))

    async def update_finances(self, **fields: object) -> str:
        """The person's figures, and the ceiling on the two payments together they derive once
        none is missing."""
        data, _ = await self._whole().save_told_finances(fields)
        return summary(data)

    async def show_scenario(
        self,
        cpi_per_year: str | None,
        prime_per_year: str | None,
        cpi_like_last_years: int | None = None,
        prime_like_last_years: int | None = None,
    ) -> str:
        """One table of both parts' options. The cheapest is told of each part on its own, since
        the parts borrow different amounts and compete for nothing."""
        options = await self._deps.options.list(self._check_id)
        shown = await self._whole().put_scenario(
            options, cpi_per_year, prime_per_year, cpi_like_last_years, prime_like_last_years
        )
        recommendation = await self._deps.rolling_recommendations.latest(self._check_id)
        leaders = [
            f"Of the {part} part: "
            + shown.of_part(part).leader(
                None if recommendation is None else recommendation.choice(part).preferred
            )
            for part in PARTS
            if any(part_of(option) == part for option in options)
        ]
        return (
            f"{shown.where} {' '.join(leaders)} Reply with one sentence for each part named here, "
            f"and nothing else: that its cheapest is preferred in this scenario, {SCENARIO_REASON}"
        )

    def _whole(self) -> CheckTools:
        """Today's tools on the check as a whole, for what is no part's own."""
        return CheckTools(self._user_id, self._check_id, self._deps)

    async def _rolling_check(self) -> RollingCheck:
        check = await self._deps.checks.get(self._user_id, self._check_id)
        assert isinstance(check, RollingCheck), f"check {self._check_id} is not a rolling check"
        return check

    async def _save_plan(self, plan: RollingPlan, purpose: str | None) -> dict[str, object]:
        await self._deps.checks.set_rolling(self._check_id, plan, purpose)
        data = _plan_data(plan, purpose)
        await self._deps.sink.emit(self._check_id, ROLLING_SET, data)
        return data

    async def save_offer(
        self,
        tracks: Sequence[Mapping[str, object]],
        lender: str | None = None,
        offer_date: str | None = None,
        max_term_months: int | None = None,
        replaces: Sequence[str] = (),
    ) -> str:
        parts = {_part_of_method(track["method"]) for track in tracks}
        if len(parts) > 1:
            raise ToolError(
                "tracks holds a balloon beside another method, and one offer is for one part; "
                "send the balloon as an offer of its own"
            )
        # An empty list tells no part; save_offer itself refuses it.
        part = parts.pop() if parts else "regular"
        return await self.part(part).save_offer(
            tracks, lender, offer_date, max_term_months, replaces
        )

    async def save_form_offer(
        self,
        lender: str,
        tracks: Sequence[Mapping[str, object]],
        max_term_months: int,
        method: str,
        grace_months: int,
    ) -> tuple[dict[str, object], str]:
        return await self.part(_part_of_method(method)).save_form_offer(
            lender, tracks, max_term_months, method, grace_months
        )

    async def read_offer(
        self,
        lender: str | None,
        amount: object | None,
        term_months: int | None,
        stated_rate: object | None,
        monthly_payment: object | None,
        type_words: Sequence[TypeWord],
        awaiting_id: str | None,
        *,
        part: Part | None,
    ) -> str:
        """Reads an offer in words as the loan of its part: equal payments for the regular part, the
        interest alone each month for the balloon. The words of a new offer tell its part, so the
        model names it; an awaiting offer keeps the part it was read for."""
        if awaiting_id is not None:
            held = awaiting_part(await self._awaiting_offer(awaiting_id))
            if part is not None and part != held:
                raise ToolError(
                    f"awaiting offer {awaiting_id} is for the {held} part and is not read for the "
                    f"{part} part. Tell the person in one sentence to answer its card first; once "
                    "it is saved, correct it through save_offer with replaces, as an offer for "
                    f"the {part} part"
                )
            part = held
        if part is None:
            raise ToolError(
                "part is missing; ask the person whether the offer is for the regular loan or for "
                "the balloon, then call read_offer again"
            )
        return await self.part(part).read_offer(
            lender, amount, term_months, stated_rate, monthly_payment, type_words, awaiting_id
        )

    async def save_examples(self, *, beside_awaiting: bool = False) -> None:
        """Saves the example of each part that lacks one, all or none. A part whose offer awaits
        its lender gets one only when beside_awaiting."""
        missing = {
            part: await self.part(part).missing_example(beside_awaiting=beside_awaiting)
            for part in PARTS
        }
        async with self._deps.transaction():
            await self._add_examples(
                {part: example for part, example in missing.items() if example is not None}
            )

    async def _add_examples(self, examples: Mapping[Part, PricedExample]) -> None:
        for part, example in examples.items():
            await self.part(part).add_example(example)

    async def recommend_when_due(self) -> str | None:
        """Gives an emptied part its example again and recommends when due. Returns recommend's
        result, None when the card already describes the check."""
        await self.save_examples()
        return await self.recommend() if await self.recommendation_due() else None

    async def recommendation_due(self) -> bool:
        """Whether the check holds a real offer and its stored recommendation is absent or names
        other options, another ceiling or another sum than recommend would."""
        check = await self._rolling_check()
        if not any((await self._offers()).values()):
            return False
        stored = await self._deps.rolling_recommendations.latest(self._check_id)
        if stored is None:
            return True
        ranking = await self._ranking(check, _picks_of(await self._last_shown()))
        return _compared(stored) != _compared(_recommendation(check, ranking))

    async def recommend(self) -> str:
        """Code's recommendation, one offer per part. The two payments are tested together, so a
        part with no real offer needs its example in the sum, even beside an awaiting offer."""
        check = await self._rolling_check()
        await self.save_examples(beside_awaiting=True)
        shown = await self._last_shown()
        return await self._present(check, await self._ranking(check, _picks_of(shown)), shown)

    async def choose_option(self, option_id: str, person_words: str) -> str:
        """Recommends the offer the person chose for its part. Refused for an option that is no
        real offer of the check, and for one that fits the ceiling beside no offer of the other
        part. The person's pick for the other part stays when it fits beside this one; otherwise
        that part moves to its cheapest offer that does."""
        quoted_choice(person_words)
        check = await self._rolling_check()
        every = [offer for held in (await self._offers()).values() for offer in held]
        option = next((offer for offer in every if offer.id == option_id), None)
        if option is None:
            raise ToolError(
                f"option_id: this check has no offer {option_id!r}; the offers the person can "
                f"choose are: {option_names(every)}"
            )
        await self.save_examples(beside_awaiting=True)
        shown = await self._last_shown()
        chosen: Picks = {part_of(option): option.id}
        offers, pairs = await self._offered_pairs()
        ceiling = check.payment_ceiling
        ranking = _picked_ranking(offers, pairs, [{**_picks_of(shown), **chosen}, chosen], ceiling)
        if ranking is None:
            assert ceiling is not None, "every pair fits a check with no ceiling"
            least = min(_payment_together(pair.values()) for pair in _holding(pairs, chosen))
            raise choice_above_ceiling(
                f"option {option.id}, even beside the lowest payment of the other part, brings "
                "the two monthly payments together to a sum",
                least,
                ceiling,
            )
        return await self._present(check, ranking, shown)

    async def _offers(self) -> dict[Part, list[Option]]:
        return {part: await self.part(part).offers() for part in PARTS}

    async def _last_shown(self) -> RollingRecommendation | None:
        """The recommendation the person last saw of the plan as it stands. It is read from the
        events, since a change to the offers removes the stored one and must not lose the
        person's picks."""
        shown = await self._deps.sink.since(self._check_id, ROLLING_RECOMMENDED, ROLLING_SET)
        return RollingRecommendation.from_json(shown[-1]) if shown else None

    async def _ranking(self, check: RollingCheck, picks: Picks) -> _Ranking:
        """The preferred pair under the check's ceiling: the picks hold while a pair of them
        fits, then the rule alone chooses, and with no pair that fits, the lowest payments."""
        offers, pairs = await self._offered_pairs()
        ranking = _picked_ranking(offers, pairs, [picks, {}], check.payment_ceiling)
        if ranking is not None:
            return ranking
        return _Ranking(offers, {}, min(pairs, key=lambda pair: _payment_together(pair.values())))

    async def _offered_pairs(self) -> tuple[dict[Part, list[Option]], list[Pair]]:
        """Each part's real offers, and every pair of one of them per part, the example standing
        for a part with none."""
        offers = await self._offers()
        candidates = [offers[part] or [await self.part(part).example()] for part in PARTS]
        return offers, [dict(zip(PARTS, pair, strict=True)) for pair in product(*candidates)]

    async def _present(
        self, check: RollingCheck, ranking: _Ranking, shown: RollingRecommendation | None
    ) -> str:
        """Saves and shows the recommendation, and returns what the model explains the card
        from. shown is the one the card showed before it."""
        recommendation = _recommendation(check, ranking)
        async with self._deps.transaction():
            await self._deps.rolling_recommendations.save(recommendation)
            await self._deps.sink.emit(
                self._check_id, ROLLING_RECOMMENDED, recommendation.to_json()
            )
        ceiling, together = check.payment_ceiling, shekels(ranking.payment_together)
        data: dict[str, object] = {"recommendation": "presented", "chosen_by": _PAIR_RULE}
        for part in PARTS:
            data |= _part_data(part, ranking)
        data |= {"payment_together": together, "payment_ceiling": ceiling}
        if shown is not None and _preferred_ids(shown) == _preferred_ids(recommendation):
            data["preferred_unchanged"] = PREFERRED_UNCHANGED
        if ceiling is not None and recommendation.above_ceiling:
            data["next_step"] = _ABOVE_CEILING.format(gap=together - shekels(ceiling))
        elif ceiling is not None:
            data["ceiling_margin"] = ceiling_margin(together, shekels(ceiling))
        return summary(data)


def _payment_together(options: Iterable[Option]) -> Decimal:
    return sum((option.summary.peak_payment for option in options), Decimal(0))


def _holding(pairs: Iterable[Pair], picks: Picks) -> list[Pair]:
    return [pair for pair in pairs if all(pair[part].id == pick for part, pick in picks.items())]


def _picked_ranking(
    offers: Mapping[Part, Sequence[Option]],
    pairs: Sequence[Pair],
    attempts: Iterable[Picks],
    ceiling: Decimal | None,
) -> _Ranking | None:
    """The pair cheapest in total of those that hold the first attempt's picks and whose payments
    together fit the ceiling, by the next attempt when no pair does; None when none has one. A
    pick whose offer left the check is no pick."""
    for attempt in attempts:
        picks = {
            part: pick
            for part, pick in attempt.items()
            if any(offer.id == pick for offer in offers[part])
        }
        fitting = [
            pair
            for pair in _holding(pairs, picks)
            if within_ceiling_together(_payment_together(pair.values()), ceiling)
        ]
        if fitting:
            cheapest = min(
                fitting, key=lambda pair: sum(o.summary.total_paid for o in pair.values())
            )
            return _Ranking(offers, picks, cheapest)
    return None


def _recommendation(check: RollingCheck, ranking: _Ranking) -> RollingRecommendation:
    assert any(ranking.offers.values()), "a recommendation is made once the check has an offer"
    return RollingRecommendation(
        check_id=check.id,
        regular=ranking.choice("regular"),
        balloon=ranking.choice("balloon"),
        payment_ceiling=check.payment_ceiling,
        ceiling_source=check.ceiling_source,
        payment_together=ranking.payment_together,
        example_parts=tuple(part for part in PARTS if not ranking.offers[part]),
        reasoning=_why(ranking, check.payment_ceiling),
    )


def _compared(recommendation: RollingRecommendation) -> tuple[object, ...]:
    """What tells a recommendation from an outdated one: its options, ceiling and sum."""
    return (
        recommendation.regular,
        recommendation.balloon,
        recommendation.payment_ceiling,
        recommendation.payment_together,
    )


def _picks_of(shown: RollingRecommendation | None) -> dict[Part, str]:
    if shown is None:
        return {}
    picks: dict[Part, str | None] = {part: shown.choice(part).person_choice for part in PARTS}
    return {part: pick for part, pick in picks.items() if pick is not None}


def _preferred_ids(recommendation: RollingRecommendation) -> tuple[str | None, str | None]:
    return recommendation.regular.preferred, recommendation.balloon.preferred


def _why(ranking: _Ranking, ceiling: Decimal | None) -> str:
    offered = [part for part in PARTS if ranking.offers[part]]
    ruled = [part for part in offered if part not in ranking.picks]
    above = not within_ceiling_together(ranking.payment_together, ceiling)
    sentences = [_WHY_PICKED.format(where=_FOR_PART[part]) for part in ranking.picks]
    if ruled:
        if all(len(ranking.offers[part]) == 1 for part in ruled):
            rule = WHY_ONLY
        elif above:
            rule = _WHY_LOWEST_PAYMENT
        elif all(ranking.pair[part] == ranking.offers[part][0] for part in ruled):
            rule = WHY_CHEAPEST
        else:
            rule = _WHY_CHEAPEST_FITTING
        where = _IN_EVERY_PART if len(ruled) == len(PARTS) else _FOR_PART[ruled[0]]
        sentences.append(f"{where}, {rule}")
    if above:
        sentences.append(_WHY_ABOVE)
    return " ".join(sentences)


def _part_data(part: Part, ranking: _Ranking) -> dict[str, object]:
    """One part of the recommendation as its result tells it to the model."""
    preferred, choice = ranking.pair[part], ranking.choice(part)
    if choice.preferred is None:
        return {
            f"{part}_preferred_option_id": None,
            f"{part}_example": f"{preferred.id}: this part has no compared offer yet, so an "
            f"example's payment of {shekels(preferred.summary.peak_payment)} stands in "
            "payment_together; say it is an example and never call it preferred",
        }
    data: dict[str, object] = {
        f"{part}_preferred_option_id": preferred.id,
        f"{part}_lender": preferred.lender,
        f"{part}_picked_by_the_person": choice.person_choice is not None,
        f"{part}_figures": figures_text(preferred),
        f"{part}_price": price_text(preferred),
        f"{part}_alternative_option_id": choice.alternative,
    }
    for offer in ranking.offers[part]:
        if offer.id == choice.alternative:
            data[f"{part}_alternative_lender"] = offer.lender
            data[f"{part}_alternative_figures"] = figures_text(offer)
            data[f"{part}_alternative_price"] = price_text(offer)
    return data


def _plan_of(price: Decimal, own_capital: Decimal, years: int, sale_price: Decimal) -> RollingPlan:
    if years not in ROLLING_YEARS:
        raise RollingPlanError(
            "years", f"years must be a whole number, {ROLLING_YEARS[0]} to {ROLLING_YEARS[-1]}"
        )
    return RollingPlan(
        price=price, own_capital=own_capital, sale_price=sale_price, months=years * 12
    )


def _plan_data(plan: RollingPlan, purpose: str | None) -> dict[str, object]:
    """The plan as rolling.set carries it."""
    return {
        **plan.to_json(),
        "purpose": purpose,
        **{part: str(plan.amount_of(part)) for part in PARTS},
    }


def _months(check: LoanCheck) -> int:
    assert check.term_months is not None, "a part runs for the plan's months"
    return check.term_months


def _part_of_method(method: object) -> Part:
    """part_of_track's rule for a track that may not state its balloon yet, or state a partial
    one, which the balloon part refuses."""
    return "balloon" if method == "balloon" else "regular"
