"""mortgage plans

A mortgage folder's plan, and its tracks' names and order, become rows: mortgage_plans holds the
one plan of each folder that holds a track, and mortgage_tracks each track by its check. Both
are filled from what the folders and their tracks stored as events.

A plan takes the terms of the folder's mortgage.planned event when the folder's oldest track was
loaded right before it, the way the plan form loads. The form's first folders hold no such
event: their oldest track names the form's lender, and they become planned with no terms. Any
other mortgage is held. A track's name
is that of its check's track.loaded event, and its position follows the number its name ends
with, as the checks list ordered tracks. A track's check that cannot be placed stops the
migration with the check's id.

Revision ID: 0018
Revises: 0017
"""

import re
import uuid
from collections.abc import Mapping, Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

_NAME_NUMBER = re.compile(r"\d+$")


def upgrade() -> None:
    plans = op.create_table(
        "mortgage_plans",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("folder_id", sa.Text(), sa.ForeignKey("checks.id"), nullable=False, unique=True),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("amount", sa.Numeric(), nullable=True),
        sa.Column("payment_limit", sa.Numeric(), nullable=True),
        sa.Column("term_months", sa.Integer(), nullable=True),
        sa.Column("offer_fixed_rate", sa.Numeric(), nullable=True),
        sa.Column("offer_prime_margin", sa.Numeric(), nullable=True),
        sa.Column("offer_linked_rate", sa.Numeric(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    tracks = op.create_table(
        "mortgage_tracks",
        sa.Column("check_id", sa.Text(), sa.ForeignKey("checks.id"), primary_key=True),
        sa.Column("plan_id", sa.Text(), sa.ForeignKey("mortgage_plans.id"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("name", sa.Text(), nullable=True),
        sa.UniqueConstraint("plan_id", "position"),
    )
    op.create_index("ix_mortgage_tracks_plan_id", "mortgage_tracks", ["plan_id"])
    assert plans is not None and tracks is not None
    connection = op.get_bind()
    stray = connection.execute(
        sa.text(
            "SELECT track.id FROM checks track LEFT JOIN checks folder "
            "ON folder.id = track.folder_id AND folder.folder "
            "WHERE track.folder_id IS NOT NULL AND folder.id IS NULL ORDER BY track.id"
        )
    ).scalars()
    for check_id in stray:
        raise RuntimeError(f"check {check_id} names a folder that is no mortgage folder")
    folders = connection.execute(
        sa.text(
            "SELECT DISTINCT folder_id FROM checks WHERE folder_id IS NOT NULL ORDER BY folder_id"
        )
    ).scalars()
    for folder_id in list(folders):
        loaded = connection.execute(
            sa.text(
                "SELECT id, created_at FROM checks WHERE folder_id = :folder "
                "ORDER BY created_at, id"
            ),
            {"folder": folder_id},
        ).fetchall()
        tracks_loaded = [_loaded(connection, check_id) for check_id, _ in loaded]
        names = [each["name"] for each in tracks_loaded]
        oldest_id, oldest_at = loaded[0]
        plan_id = str(uuid.uuid4())
        op.bulk_insert(
            plans,
            [
                {
                    "id": plan_id,
                    "folder_id": folder_id,
                    "created_at": oldest_at,
                    **_terms(connection, folder_id, oldest_id, tracks_loaded[0]),
                }
            ],
        )
        op.bulk_insert(
            tracks,
            [
                {"check_id": check_id, "plan_id": plan_id, "position": position, "name": name}
                for (check_id, _), name, position in zip(
                    loaded, names, _positions(names), strict=True
                )
            ],
        )


def _loaded(connection: sa.Connection, check_id: str) -> Mapping[str, Any]:
    """The one track.loaded event the track's check holds, with the track's name."""
    loaded = connection.execute(
        sa.text("SELECT data FROM check_events WHERE check_id = :id AND type = 'track.loaded'"),
        {"id": check_id},
    ).fetchall()
    if len(loaded) != 1:
        raise RuntimeError(
            f"check {check_id} sits in a folder and holds {len(loaded)} track.loaded events, "
            "not one"
        )
    return loaded[0][0]


def _positions(names: Sequence[str | None]) -> list[int]:
    """Each track's position, from 1, by the number its name ends with; a name that ends with
    none, and no name, follow, and equal numbers keep the order given."""

    def number(name: str | None) -> float:
        found = None if name is None else _NAME_NUMBER.search(name)
        return float("inf") if found is None else int(found.group())

    placed = sorted(range(len(names)), key=lambda index: number(names[index]))
    positions = [0] * len(names)
    for place, index in enumerate(placed, 1):
        positions[index] = place
    return positions


_HELD: Mapping[str, Any] = {
    "state": "held",
    "amount": None,
    "payment_limit": None,
    "term_months": None,
    "offer_fixed_rate": None,
    "offer_prime_margin": None,
    "offer_linked_rate": None,
}


# The lender the plan form names its tracks under.
_FORM_LENDER = "תכנון"


def _terms(
    connection: sa.Connection, folder_id: str, oldest_id: str, oldest: Mapping[str, Any]
) -> Mapping[str, Any]:
    """The plan's terms: those of the mortgage.planned event that directly follows the load of
    the folder's oldest track, among the folder's loads and plans. With no such event the plan
    is planned with no terms when that track, by its track.loaded event oldest, names the form's
    lender, and held otherwise."""
    by_form = oldest["lender"] == _FORM_LENDER
    unrecorded = {**_HELD, "state": "planned"} if by_form else _HELD
    events = connection.execute(
        sa.text(
            "SELECT type, data FROM check_events WHERE check_id = :id "
            "AND type IN ('mortgage_tracks.added', 'mortgage.planned') ORDER BY seq"
        ),
        {"id": folder_id},
    ).fetchall()
    for index, (kind, data) in enumerate(events):
        following = events[index + 1] if index + 1 < len(events) else None
        if kind != "mortgage_tracks.added":
            continue
        if all(created["check_id"] != oldest_id for created in data["created"]):
            continue
        if following is None or following[0] != "mortgage.planned":
            return unrecorded
        planned = following[1]
        offer = planned.get("offer")
        return {
            "state": "planned" if offer is None else "offered",
            "amount": planned["amount"],
            "payment_limit": planned["payment_limit"],
            "term_months": planned["term_months"],
            "offer_fixed_rate": None if offer is None else offer["fixed_rate"],
            "offer_prime_margin": None if offer is None else offer["prime_margin"],
            "offer_linked_rate": None if offer is None else offer["linked_rate"],
        }
    return unrecorded


def downgrade() -> None:
    op.drop_index("ix_mortgage_tracks_plan_id", table_name="mortgage_tracks")
    op.drop_table("mortgage_tracks")
    op.drop_table("mortgage_plans")
