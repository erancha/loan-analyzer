"""Event delivery ports: how the application reports what happens on a check to the person's page.

- EventSink: stored events, replayed when the page reconnects, and live-only events
- EventBus: fan-out of events to the subscribers of a channel, in this process
- The event types a check's log and stream carry, named once for every emitter

Event data is JSON-ready: money as decimal strings, dates and datetimes as ISO strings.
"""

import asyncio
from collections.abc import Mapping
from contextlib import AbstractAsyncContextManager
from typing import Any, Protocol, runtime_checkable

MESSAGE_USER = "message.user"
# Stored beside the message.user of a send the model answers; the message cap counts these, so a
# send code answers costs the person nothing. No page listens for it.
MESSAGE_COUNTED = "message.counted"
MESSAGE_DELTA = "message.delta"
# Live only: a streamed reply the page drops, since it will be rewritten.
MESSAGE_RETRACTED = "message.retracted"
MESSAGE_ASSISTANT = "message.assistant"
# Live only: a model call of the running turn started (no tools) or chose the tools it runs next,
# so the page shows that the turn moves and what it does.
TURN_STEP = "turn.step"
TURN_STATUS = "turn.status"
TURN_FAILED = "turn.failed"
LOAN_SET = "loan.set"
TERM_SET = "term.set"
CEILING_SET = "ceiling.set"
FINANCES_UPDATED = "finances.updated"
OPTION_SAVED = "option.saved"
# A check's examples go once it holds a real offer or an offer awaiting its lender, with a
# recommendation that names one.
EXAMPLES_REMOVED = "examples.removed"
# What no longer holds left the check's options: on a new loan amount the options of another
# amount, on a new term the offers held for their lenders' answer on it and those whose grace
# period reaches it, on a changed plan of a rolling check the examples and the offers whose grace
# period reaches its months, and with each the recommendation made for the previous one. A corrected
# offer also sends it for the offer it replaces, and an offer saved with a longest term below the
# check's for itself, each with a recommendation that names it.
OPTIONS_REMOVED = "options.removed"
RECOMMENDATION_PRESENTED = "recommendation.presented"
# An offer that awaits its lender's answer, on its type or, when its quote does not cover the
# check's loan amount and term, on lending them; emitted again when a later message changes it.
OFFER_AWAITING = "offer.awaiting"
OFFER_IDENTIFIED = "offer.identified"
OFFER_UNRECOGNIZED = "offer.unrecognized"
# An awaiting offer became a saved offer, with the reading it was saved by: the one the person
# confirmed on its card, the one its lender agreed to lend at the loan amount, or the one a later
# detail identified, which its card may not hold.
OFFER_SETTLED = "offer.settled"
# An offer left the check: one awaiting its lender, who does not lend the loan amount for the
# check's term on the same terms, or one, saved or awaiting, whose grace period reaches the check's
# new term, whose event alone holds grace_months.
OFFER_DROPPED = "offer.dropped"
# The person reported taking a loan on one of the check's offers: the offer beside the loan as
# its lender approved it, for the person to confirm with the day of its first payment and the day
# the loan was paid out.
TAKEN_PROPOSED = "taken.proposed"
# The person confirmed the report: the check's loan, with the balance left after each payment.
# One confirmed with the day it was paid out is priced from that day, and holds the day and, as
# an option.saved event does, the engine's simulation of it under "result".
TAKEN_CONFIRMED = "taken.confirmed"
# The report, confirmed or not, was taken back. No data.
TAKEN_WITHDRAWN = "taken.withdrawn"
QUESTION_ASKED = "question.asked"
CHART_SHOWN = "chart.shown"
# The person asked what to do now: the page shows where the check stood at this point of its
# events. No data.
STATUS_SHOWN = "status.shown"
# Stored on the check whose chat described tracks of the person's existing mortgage: the checks
# created for them, in the order described, and the tracks not loaded with their reasons.
MORTGAGE_TRACKS_ADDED = "mortgage_tracks.added"
# The first event of a check created for a track of an existing mortgage: what was loaded, and
# the bank's next payment beside code's first payment when the two differ.
TRACK_LOADED = "track.loaded"
# The person made a new check a mortgage folder, which holds no loan and opens a check of its own
# for each track loaded into it. No data.
MORTGAGE_FOLDER = "mortgage.folder"
# Stored on a mortgage folder once its plan form's tracks are loaded: the amount planned, the term
# the plan ran at, the payment ceiling the person asked for or null when they gave a term, and
# the tracks' first payments together.
MORTGAGE_PLANNED = "mortgage.planned"
# Stored on a mortgage folder once its chat changed the terms of tracks: each changed track's
# check, name, new term and first payment at it, the tracks' first payments together after the
# change, and the mortgage's payment ceiling they were held against, null with none.
MORTGAGE_TERMS_CHANGED = "mortgage.terms_changed"
# Stored on a mortgage folder once a statement the person uploaded is read: its totals, the
# totals its tracks miss and each track's figures, which wait for the person's confirmation.
STATEMENT_READ = "statement.read"
# The plan of a rolling check, set or changed: its price, own capital, sale price and months, its
# goal, null with none, and the amounts of its two loans, regular and balloon.
ROLLING_SET = "rolling.set"
# The person asked to build a rolling plan in the chat: until the check becomes a rolling check, a
# loan's or a folder, its turns collect the plan's four figures. No data.
ROLLING_COLLECTING = "rolling.collecting"
# A rolling check's recommendation: each loan's preferred option and alternative, and the two
# payments together with the ceiling they are tested against.
ROLLING_RECOMMENDED = "rolling.recommended"
SCENARIO_SHOWN = "scenario.shown"
SCENARIO_RECALLED = "scenario.recalled"
# Stored on a mortgage folder: the comparison of its named tracks with the market's average, a
# row per track and the totals, as the page draws it as a table.
REFINANCE_SHOWN = "refinance.shown"
# The same comparison asked for again while the latest table still holds it; no data, since the
# page leads to that latest table.
REFINANCE_RECALLED = "refinance.recalled"
# The month-by-month repayment schedule of one option, from the simulation its total was saved
# with, as rows the page shows; a snapshot, so a later reprice or removal of the option leaves it.
SCHEDULE_SHOWN = "schedule.shown"
CHECK_ARCHIVED = "check.archived"
CHECK_RESTORED = "check.restored"
CHECK_CLONED = "check.cloned"


@runtime_checkable
class EventSink(Protocol):
    async def emit(self, check_id: str, type: str, data: Mapping[str, object]) -> None:
        """Stores the event, then publishes it."""
        ...

    async def publish_live(self, check_id: str, type: str, data: Mapping[str, object]) -> None:
        """Publishes the event to open pages without storing it."""
        ...

    async def latest(self, check_id: str, type: str) -> Mapping[str, object] | None:
        """The data of the check's latest stored event of this type; None when it has none."""
        ...

    async def all_of(self, check_id: str, type: str) -> list[Mapping[str, object]]:
        """The data of the check's stored events of this type, oldest first."""
        ...

    async def since(self, check_id: str, type: str, after: str) -> list[Mapping[str, object]]:
        """The data of the check's stored events of this type after its latest event of the type
        after, oldest first; all of them when it has none of that one."""
        ...


class EventBus(Protocol):
    async def publish(self, channel: str, event: dict[str, Any]) -> None:
        """Delivers the event to every current subscriber of the channel."""
        ...

    def subscribe(self, channel: str) -> AbstractAsyncContextManager[asyncio.Queue[dict[str, Any]]]:
        """Subscribes for the context's duration; the queue receives events published meanwhile."""
        ...
