"""The event sink's save of several writes together: its events reach open pages only once the
save is kept, and never when it is not."""

import pytest

from fakes import Clock, InMemoryCheckEventStore, InMemoryCheckRepository, SnapshotTransaction
from loan_agent.adapters.memory_bus import InMemoryEventBus
from loan_agent.application.event_sink import CheckEventSink, check_channel
from loan_agent.domain.models import Check, Finances

PERSON = "1001"
CHECK = "check-1"


class World:
    def __init__(self) -> None:
        clock = Clock()
        self.checks = InMemoryCheckRepository()
        self.store = InMemoryCheckEventStore(self.checks, clock)
        self.bus = InMemoryEventBus()
        self.sink = CheckEventSink(
            self.store, self.bus, SnapshotTransaction(self.checks, self.store)
        )
        self._clock = clock

    async def open(self) -> None:
        await self.checks.add(
            Check(CHECK, PERSON, self._clock(), None, None, None, None, Finances())
        )


@pytest.fixture
async def world() -> World:
    made = World()
    await made.open()
    return made


async def test_events_of_a_save_reach_the_page_only_when_the_save_ends(world: World) -> None:
    async with world.bus.subscribe(check_channel(CHECK)) as published:
        async with world.sink.saved_together():
            await world.sink.emit(CHECK, "track.loaded", {"name": "מסלול 1"})
            await world.sink.emit(CHECK, "mortgage_tracks.added", {"created": []})

            assert published.empty()
            assert await world.sink.all_of(CHECK, "track.loaded") == [{"name": "מסלול 1"}]

        first, second = published.get_nowait(), published.get_nowait()

    assert [first["type"], second["type"]] == ["track.loaded", "mortgage_tracks.added"]
    assert [first["seq"], second["seq"]] == [1, 2]


async def test_a_save_that_raises_keeps_no_event_and_publishes_none(world: World) -> None:
    async with world.bus.subscribe(check_channel(CHECK)) as published:
        with pytest.raises(RuntimeError, match="cut short"):
            async with world.sink.saved_together():
                await world.sink.emit(CHECK, "track.loaded", {"name": "מסלול 1"})
                raise RuntimeError("cut short")

        assert published.empty()

    assert await world.store.list(CHECK, 0) == []


async def test_an_event_outside_a_save_is_published_at_once(world: World) -> None:
    async with world.bus.subscribe(check_channel(CHECK)) as published:
        await world.sink.emit(CHECK, "turn.status", {"status": "idle"})

        assert published.get_nowait()["type"] == "turn.status"


async def test_a_save_inside_another_publishes_when_the_outer_one_ends(world: World) -> None:
    async with world.bus.subscribe(check_channel(CHECK)) as published:
        async with world.sink.saved_together():
            async with world.sink.saved_together():
                await world.sink.emit(CHECK, "track.loaded", {"name": "מסלול 1"})

            assert published.empty()

        assert published.get_nowait()["type"] == "track.loaded"
