"""A mortgage a person holds, as a model read it from their bank's payoff statement or from
their own description: the reading's figures as exact values, checked against the totals the
statement prints, and turned into the tracks a mortgage folder loads. Code takes every figure
as printed and computes the rest; the model computes none.

- READING_INSTRUCTION, READING_SCHEMA: what a model is told of a text, and the JSON it returns
- statement_from(): a reading as a Statement, None for a text that holds no mortgage; raises
  StatementReadingError for a reading code cannot take the figures from
- totals_missed(): the totals the statement prints that its tracks do not add up to
- statement_figures(): the statement's tracks as the figures mortgage_text writes and loads
- payment_checks(): each track's payment as the engine prices it, beside whether the statement's
  payment is a different one, or why the track cannot load
- statement_record(), recorded_figures(): a read statement as the event that puts it on the
  person's screen for their confirmation, and that event's tracks as figures again
- CorrectedTrack, revised_record(): the tracks as the person corrected them on that screen, and
  the record that takes their place
"""

import calendar
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from importlib.resources import files
from typing import Any, Literal, cast, get_args

from loan_agent.application.loaded_tracks import (
    PAYMENT_MISMATCH,
    LoadedTrack,
    Skipped,
    loaded_track,
    months_between,
)
from loan_agent.application.mortgage_text import TrackFigures, described_tracks
from loan_agent.ports.engine import EngineError, LoanEngine

StatementKind = Literal["fixed", "prime", "changing"]
_KINDS: tuple[StatementKind, ...] = get_args(StatementKind)
# A bank rounds each printed figure, so sums agree within a shekel.
_TOTAL_TOLERANCE = Decimal(1)
# The payment a statement prints is the bank's last charge. On an unlinked track it is the
# payment code computes, to the shekel. On a linked one the index has moved since that charge,
# so PAYMENT_MISMATCH of the payment is allowed.
_PAYMENT_TOLERANCE = Decimal(1)
# A bank charges a prime track's month by its days out of this many, at the annual rate.
_DAYS_IN_YEAR = 365
# The months before a statement's own whose days its last charge may have covered: the month
# before, or the one before that when the statement's month has not been charged yet.
_MONTHS_CHARGED = 2
# The precision of a by-days rate handed to the engine; finer changes no payment by an agora.
_RATE_PLACES = Decimal("0.000001")
_NUMBER_DECORATION = re.compile(r"[₪%,\s]")

READING_INSTRUCTION = (files(__package__) / "prompts" / "mortgage_reading.md").read_text(
    encoding="utf-8"
)
_TEXT = {"type": ["string", "null"]}


def _object(properties: Mapping[str, object]) -> dict[str, object]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


READING_SCHEMA = _object(
    {
        "is_mortgage": {"type": "boolean"},
        "bank": _TEXT,
        "statement_date": _TEXT,
        "total_payoff": _TEXT,
        "total_monthly_payment": _TEXT,
        "other_fees": _TEXT,
        "tracks": {
            "type": "array",
            "items": _object(
                {
                    "bank_number": _TEXT,
                    "kind": {"type": "string", "enum": list(_KINDS)},
                    "cpi_linked": {"type": "boolean"},
                    "principal_balance": _TEXT,
                    "linkage_on_principal": _TEXT,
                    "payoff_amount": _TEXT,
                    "rate": _TEXT,
                    "prime_margin": _TEXT,
                    "end_date": _TEXT,
                    "monthly_payment": _TEXT,
                    "next_rate_change_date": _TEXT,
                }
            ),
        },
    }
)


class StatementReadingError(ValueError):
    """A reading holds a mortgage, and a figure code needs of it is absent or unreadable."""


@dataclass(frozen=True)
class StatementTrack:
    number: str | None
    """The bank's own number of the track, as its statement prints it."""
    kind: StatementKind
    cpi_linked: bool
    principal: Decimal
    """The principal still owed, ₪, without linkage."""
    linkage: Decimal | None
    rate: Decimal
    """The annual percent charged today."""
    prime_margin: Decimal | None
    end: date
    """The month of the last payment."""
    payment: Decimal | None
    payoff: Decimal | None
    """What paying the track off costs, ₪, as the statement totals it."""
    next_change: date | None
    """For a changing track, the first month of a payment at a new rate."""


@dataclass(frozen=True)
class Statement:
    bank: str | None
    issued: date | None
    total_payoff: Decimal | None
    total_payment: Decimal | None
    fees: Decimal | None
    """Fees the statement adds to the tracks' payoff amounts in its total."""
    tracks: tuple[StatementTrack, ...]


def _number(holder: Mapping[str, Any], key: str) -> Decimal | None:
    printed = holder[key]
    if printed is None:
        return None
    try:
        number = Decimal(_NUMBER_DECORATION.sub("", printed))
    except InvalidOperation:
        raise StatementReadingError(f"{key} is no number: {printed!r}") from None
    if not number.is_finite():
        raise StatementReadingError(f"{key} is no number: {printed!r}")
    return number


def _percent(holder: Mapping[str, Any], key: str) -> Decimal | None:
    """A rate without the zeros a bank pads it with: 4.270000 is 4.27."""
    number = _number(holder, key)
    if number is None:
        return None
    whole = number == number.to_integral_value()
    return number.quantize(Decimal(1)) if whole else number.normalize()


def _date(holder: Mapping[str, Any], key: str) -> date | None:
    printed = holder[key]
    if printed is None:
        return None
    try:
        return date.fromisoformat(printed)
    except ValueError:
        raise StatementReadingError(f"{key} is no ISO date: {printed!r}") from None


def _required[T](value: T | None, key: str) -> T:
    if value is None:
        raise StatementReadingError(f"a track states no {key}")
    return value


def _track(read: Mapping[str, Any]) -> StatementTrack:
    if read["kind"] not in _KINDS:
        raise StatementReadingError(f"kind is none of {', '.join(_KINDS)}: {read['kind']!r}")
    return StatementTrack(
        number=read["bank_number"],
        kind=read["kind"],
        cpi_linked=read["cpi_linked"],
        principal=_required(_number(read, "principal_balance"), "principal_balance"),
        linkage=_number(read, "linkage_on_principal"),
        rate=_required(_percent(read, "rate"), "rate"),
        prime_margin=_percent(read, "prime_margin"),
        end=_required(_date(read, "end_date"), "end_date"),
        payment=_number(read, "monthly_payment"),
        payoff=_number(read, "payoff_amount"),
        next_change=_date(read, "next_rate_change_date"),
    )


def statement_from(reading: Mapping[str, object]) -> Statement | None:
    """reading follows READING_SCHEMA, as the provider guarantees of a model's answer."""
    read = cast(Mapping[str, Any], reading)
    if not read["is_mortgage"]:
        return None
    if not read["tracks"]:
        raise StatementReadingError("the reading holds a mortgage and no track")
    return Statement(
        bank=read["bank"],
        issued=_date(read, "statement_date"),
        total_payoff=_number(read, "total_payoff"),
        total_payment=_number(read, "total_monthly_payment"),
        fees=_number(read, "other_fees"),
        tracks=tuple(_track(track) for track in read["tracks"]),
    )


def _adds_up(total: Decimal | None, parts: Sequence[Decimal | None]) -> bool:
    """Whether parts add up to total; a total or a part the statement does not print leaves
    nothing to check."""
    if total is None or any(part is None for part in parts):
        return True
    return abs(total - sum(cast(Sequence[Decimal], parts))) <= _TOTAL_TOLERANCE


Missed = Literal["payoff", "payment"]


def _missed(
    total_payoff: Decimal | None,
    total_payment: Decimal | None,
    fees: Decimal | None,
    payoffs: Sequence[Decimal | None],
    payments: Sequence[Decimal | None],
) -> tuple[Missed, ...]:
    missed: list[Missed] = []
    if not _adds_up(total_payoff, [*payoffs, Decimal(0) if fees is None else fees]):
        missed.append("payoff")
    if not _adds_up(total_payment, payments):
        missed.append("payment")
    return tuple(missed)


def totals_missed(statement: Statement) -> tuple[Missed, ...]:
    """The printed totals the tracks do not add up to, a sign the reading took a figure from the
    wrong place: payoff, the tracks' payoff amounts with the fees; payment, their payments."""
    return _missed(
        statement.total_payoff,
        statement.total_payment,
        statement.fees,
        [track.payoff for track in statement.tracks],
        [track.payment for track in statement.tracks],
    )


def statement_figures(
    statement: Statement, today: date, prime: Decimal
) -> tuple[TrackFigures, ...]:
    """prime is today's, in annual percent. Raises StatementReadingError for a changing track
    with no change date."""
    return tuple(_figures(track, today, prime) for track in statement.tracks)


def _figures(track: StatementTrack, today: date, prime: Decimal) -> TrackFigures:
    if track.kind == "changing" and track.next_change is None:
        raise StatementReadingError("a changing track states no next_rate_change_date")
    rate = track.rate
    if track.kind == "prime":
        rate = track.rate - prime if track.prime_margin is None else track.prime_margin
    return TrackFigures(
        track.kind,
        rate,
        track.cpi_linked,
        track.principal,
        months_between(today, track.end),
        track.linkage,
        track.payment,
        next_change=track.next_change if track.kind == "changing" else None,
        name=None if track.number is None else f"מסלול {track.number}",
    )


@dataclass(frozen=True)
class ShownTrack:
    """A track on the card the person confirms: the figures that load, with what the card alone
    states."""

    figures: TrackFigures
    payoff: Decimal | None
    """What paying the track off costs, ₪, as the statement prints it."""
    edited: bool
    """Whether the person changed a figure of it on the card."""


@dataclass(frozen=True)
class CorrectedTrack:
    """A track as the person left it on the card: TrackFigures' fields, with the month of the
    last payment in place of the months left, beside ShownTrack's own."""

    name: str | None
    rate_kind: StatementKind
    rate: Decimal
    cpi_linked: bool
    amount: Decimal
    end: date
    linkage: Decimal | None
    next_payment: Decimal | None
    next_change: date | None
    payoff: Decimal | None
    edited: bool


def _text(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _recorded(value: str | None) -> Decimal | None:
    return None if value is None else Decimal(value)


def month_ahead(today: date, months: int) -> str:
    """The month months_between counts months to, as YYYY-MM."""
    year, month = divmod(today.year * 12 + today.month - 1 + months, 12)
    return f"{year}-{month + 1:02d}"


def _record(
    header: Mapping[str, Any],
    tracks: Sequence[ShownTrack],
    checks: Sequence[Mapping[str, Any]],
    today: date,
    *,
    revised: bool,
) -> dict[str, Any]:
    """header holds the statement's own lines: bank, issued, total_payoff, total_payment and
    fees, as the record keeps them."""
    return {
        **header,
        "revised": revised,
        "missed": list(
            _missed(
                _recorded(header["total_payoff"]),
                _recorded(header["total_payment"]),
                _recorded(header["fees"]),
                [track.payoff for track in tracks],
                [track.figures.next_payment for track in tracks],
            )
        ),
        "tracks": [
            {
                "name": track.figures.name,
                "rate_kind": track.figures.rate_kind,
                "rate": str(track.figures.rate),
                "cpi_linked": track.figures.cpi_linked,
                "amount": str(track.figures.amount),
                "months": track.figures.months,
                "end": month_ahead(today, track.figures.months),
                "linkage": _text(track.figures.linkage),
                "next_payment": _text(track.figures.next_payment),
                "next_change": (
                    None
                    if track.figures.next_change is None
                    else f"{track.figures.next_change:%Y-%m}"
                ),
                "payoff": _text(track.payoff),
                "edited": track.edited,
                **check,
            }
            for track, check in zip(tracks, checks, strict=True)
        ],
    }


def statement_record(
    statement: Statement,
    figures: Sequence[TrackFigures],
    checks: Sequence[Mapping[str, Any]],
    today: date,
) -> dict[str, Any]:
    """The data of the event that shows the person what was read: the statement's own totals,
    the totals its tracks miss, and each track's figures beside its payment check, amounts and
    rates as decimal strings. figures are statement_figures' of statement on today, and checks
    payment_checks' of them. end, the month of a track's last payment, and payoff are for the
    screen alone; months is what loads."""
    header = {
        "bank": statement.bank,
        "issued": None if statement.issued is None else statement.issued.isoformat(),
        "total_payoff": _text(statement.total_payoff),
        "total_payment": _text(statement.total_payment),
        "fees": _text(statement.fees),
    }
    tracks = [
        ShownTrack(track, read.payoff, edited=False)
        for read, track in zip(statement.tracks, figures, strict=True)
    ]
    return _record(header, tracks, checks, today, revised=False)


_HEADER = ("bank", "issued", "total_payoff", "total_payment", "fees")


def shown_track(track: CorrectedTrack, today: date) -> ShownTrack:
    figures = TrackFigures(
        track.rate_kind,
        track.rate,
        track.cpi_linked,
        track.amount,
        months_between(today, track.end),
        track.linkage,
        track.next_payment,
        next_change=track.next_change,
        name=track.name,
    )
    return ShownTrack(figures, track.payoff, track.edited)


def revised_record(
    read: Mapping[str, Any],
    tracks: Sequence[CorrectedTrack],
    checks: Sequence[Mapping[str, Any]],
    today: date,
) -> dict[str, Any]:
    """read, a statement's record, with the tracks as the person corrected them on its card in
    place of its own: the statement's own lines stay, and the totals missed are counted over
    the corrected tracks. checks are payment_checks' of the corrected tracks' figures."""
    header = {key: read[key] for key in _HEADER}
    return _record(header, [shown_track(t, today) for t in tracks], checks, today, revised=True)


def recorded_figures(record: Mapping[str, Any]) -> tuple[TrackFigures, ...]:
    """record is statement_record's, as the event log gives it back."""

    return tuple(
        TrackFigures(
            track["rate_kind"],
            Decimal(track["rate"]),
            track["cpi_linked"],
            Decimal(track["amount"]),
            track["months"],
            _recorded(track["linkage"]),
            _recorded(track["next_payment"]),
            next_change=(
                None
                if track["next_change"] is None
                else date.fromisoformat(f"{track['next_change']}-01")
            ),
            name=track["name"],
        )
        for track in record["tracks"]
    )


async def payment_checks(
    figures: Sequence[TrackFigures],
    lender: str | None,
    engine: LoanEngine,
    today: date,
    prime: Decimal,
    issued: date | None,
) -> list[dict[str, Any]]:
    """One entry per track, in order, for the person to find a figure read wrong before the
    tracks load: computed_payment, the first payment the engine prices the track at; differs,
    whether the payment the statement prints is a different one; and problem, why the track
    cannot load (a loaded track's skip reason, or refused when the engine refuses it), None when
    it can. A track with a problem is not priced. prime is today's, in annual percent, and
    issued the statement's date.

    The engine charges a twelfth of the annual rate every month. A bank charges a prime track
    by the days of the month charged, so that track's printed payment is also compared with the
    payment at each such month's rate, when the statement is dated."""
    checks: list[dict[str, Any]] = []
    for position, described in enumerate(described_tracks(lender, figures), 1):
        excerpt = cast(str, described["excerpt"])
        track = loaded_track(position, described, excerpt, lender, today, prime)
        problem: str | None = None
        computed: Decimal | None = None
        differs = False
        if isinstance(track, Skipped):
            problem = track.reason
        else:
            try:
                computed = await _first_payment(engine, track.track)
                printed = figures[position - 1].next_payment
                if printed is not None:
                    differs = not await _is_the_payment(
                        printed, computed, track, figures[position - 1], engine, prime, issued
                    )
            except EngineError:
                computed, differs, problem = None, False, "refused"
        checks.append(
            {
                "computed_payment": None if computed is None else str(computed),
                "differs": differs,
                "problem": problem,
            }
        )
    return checks


async def _first_payment(engine: LoanEngine, track: Mapping[str, object]) -> Decimal:
    return (await engine.simulate({"tracks": [track]})).figures.first_payment


async def _is_the_payment(
    printed: Decimal,
    computed: Decimal,
    track: LoadedTrack,
    figures: TrackFigures,
    engine: LoanEngine,
    prime: Decimal,
    issued: date | None,
) -> bool:
    """Whether printed, the payment a statement gives a track, is the one code computes for it:
    computed, the engine's, or for a dated statement's prime track the payment by the days of a
    month its last charge may have covered."""
    allowed = PAYMENT_MISMATCH * printed if figures.cpi_linked else _PAYMENT_TOLERANCE
    if abs(computed - printed) <= allowed:
        return True
    if figures.rate_kind != "prime" or issued is None:
        return False
    priced = {key: value for key, value in track.track.items() if key != "prime_spread"}
    for rate in _rates_by_days(prime + Decimal(cast(str, track.track["prime_spread"])), issued):
        by_days = await _first_payment(
            engine, priced | {"rate_kind": "fixed", "annual_rate": str(rate)}
        )
        if abs(by_days - printed) <= allowed:
            return True
    return False


def _rates_by_days(annual_rate: Decimal, issued: date) -> list[Decimal]:
    """The annual rates at which a twelfth is what annual_rate charges for the days of each of
    the months before issued's, the latest first."""
    rates = []
    year, month = issued.year, issued.month
    for _ in range(_MONTHS_CHARGED):
        year, month = (year - 1, 12) if month == 1 else (year, month - 1)
        days = calendar.monthrange(year, month)[1]
        rates.append(
            (annual_rate * 12 * days / _DAYS_IN_YEAR).quantize(_RATE_PLACES, ROUND_HALF_UP)
        )
    return rates
