"""A transaction over the Postgres repositories: what they write inside it is saved together when
it ends, and none of it when it raises."""

from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncEngine

from fakes import new_check
from loan_agent.adapters.postgres.orm import CheckEventRow, CheckRow
from loan_agent.adapters.postgres.repositories import (
    PostgresCheckEventStore,
    PostgresCheckRepository,
)
from loan_agent.adapters.postgres.sessions import Sessions
from loan_agent.domain.errors import CheckNotFoundError
from loan_agent.domain.models import Check
from loan_agent.platform.db import build_engine, session_factory

T0 = datetime(2026, 12, 24, 8, 0, tzinfo=UTC)
PERSON = "transaction-person"
FIRST = "11111111-0000-4000-8000-00000000aa01"
SECOND = "11111111-0000-4000-8000-00000000aa02"


@pytest.fixture
async def engine(pg_url: str) -> AsyncIterator[AsyncEngine]:
    made = build_engine(pg_url)
    yield made
    await made.dispose()


@pytest.fixture
async def sessions(engine: AsyncEngine) -> AsyncIterator[Sessions]:
    made = session_factory(engine)
    yield made
    async with made.begin() as session:
        await session.execute(delete(CheckEventRow).where(CheckEventRow.user_id == PERSON))
        await session.execute(delete(CheckRow).where(CheckRow.user_id == PERSON))


def a_check(check_id: str) -> Check:
    return new_check(check_id, PERSON, T0)


async def test_a_transaction_that_raises_saves_nothing_its_repositories_wrote(
    sessions: Sessions,
) -> None:
    checks = PostgresCheckRepository(sessions)
    events = PostgresCheckEventStore(sessions)

    with pytest.raises(RuntimeError, match="cut short"):
        async with sessions.transaction():
            await checks.add(a_check(FIRST))
            await events.append(FIRST, "track.loaded", {"name": "מסלול 1"})
            await checks.add(a_check(SECOND))
            raise RuntimeError("cut short")

    assert await checks.list(PERSON) == []
    with pytest.raises(CheckNotFoundError):
        await events.append(FIRST, "track.loaded", {})


async def test_a_transaction_that_ends_saves_everything_its_repositories_wrote(
    sessions: Sessions,
) -> None:
    checks = PostgresCheckRepository(sessions)
    events = PostgresCheckEventStore(sessions)

    async with sessions.transaction():
        await checks.add(a_check(FIRST))
        await events.append(FIRST, "track.loaded", {"name": "מסלול 1"})
        await checks.add(a_check(SECOND))

    assert sorted(check.id for check in await checks.list(PERSON)) == [FIRST, SECOND]
    assert [event.type for event in await events.list(FIRST, 0)] == ["track.loaded"]


async def test_a_read_inside_a_transaction_sees_what_it_wrote_and_another_reader_does_not(
    sessions: Sessions, engine: AsyncEngine
) -> None:
    checks = PostgresCheckRepository(sessions)
    outside = PostgresCheckRepository(session_factory(engine))

    async with sessions.transaction():
        await checks.add(a_check(FIRST))
        await checks.set_ceiling(FIRST, Decimal(2400), "stated")

        assert await checks.get(PERSON, FIRST) == replace(
            a_check(FIRST), payment_ceiling=Decimal(2400), ceiling_source="stated"
        )
        assert await outside.list(PERSON) == []

    assert [check.id for check in await outside.list(PERSON)] == [FIRST]


async def test_a_transaction_opened_inside_another_joins_it(sessions: Sessions) -> None:
    checks = PostgresCheckRepository(sessions)

    with pytest.raises(RuntimeError, match="cut short"):
        async with sessions.transaction():
            async with sessions.transaction():
                await checks.add(a_check(FIRST))
            raise RuntimeError("cut short")

    assert await checks.list(PERSON) == []
