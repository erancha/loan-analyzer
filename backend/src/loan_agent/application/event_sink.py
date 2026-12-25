"""Records each check event in the durable log, then fans it out to the check's live subscribers;
live-only events skip the log. CheckEventSink.saved_together keeps several writes as one save and
publishes its events once it is kept. HeldEventSink keeps a save's events back until its caller
places them in the log."""

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any

from loan_agent.ports.events import EventBus, EventSink
from loan_agent.ports.repositories import CheckEventStore, Transaction


def check_channel(check_id: str) -> str:
    """The bus channel that carries one check's events."""
    return f"check:{check_id}"


class CheckEventSink:
    """The EventSink of the checks, over the event log and the bus: emit stores an event and
    publishes it, publish_live publishes one without storing it, and latest, all_of and since read
    a check's stored events back. saved_together is the Transaction of the application: the
    storage's transaction, with the events emitted inside it published after it is kept."""

    def __init__(self, store: CheckEventStore, bus: EventBus, storage: Transaction) -> None:
        self._store = store
        self._bus = bus
        self._storage = storage
        # The events the open save of this task will publish, each as its channel and its wire
        # form; None outside a save.
        self._unpublished: ContextVar[list[tuple[str, dict[str, Any]]] | None] = ContextVar(
            "unpublished_events", default=None
        )

    async def emit(self, check_id: str, type: str, data: Mapping[str, object]) -> None:
        """Persists before publishing, so a subscriber never sees an event the log does not hold;
        the published event carries its seq, so a page that replayed the log can skip it, and
        the time the log stamped it with. Inside saved_together the publishing waits for the
        save."""
        stored = await self._store.append(check_id, type, data)
        timed = {"seq": stored.seq, "at": stored.created_at}
        event = _wire(type, data) | timed
        unpublished = self._unpublished.get()
        if unpublished is None:
            await self._bus.publish(check_channel(check_id), event)
        else:
            unpublished.append((check_channel(check_id), event))

    @asynccontextmanager
    async def saved_together(self) -> AsyncIterator[None]:
        """Keeps everything the repositories and this sink write inside the block as one save.
        Its events are published in order once the save is kept, so a page never shows an event
        of a save that was rolled back; a block that raises keeps and publishes nothing."""
        if self._unpublished.get() is not None:
            yield
            return
        unpublished: list[tuple[str, dict[str, Any]]] = []
        opened = self._unpublished.set(unpublished)
        try:
            async with self._storage():
                yield
        finally:
            self._unpublished.reset(opened)
        for channel, event in unpublished:
            await self._bus.publish(channel, event)

    async def publish_live(self, check_id: str, type: str, data: Mapping[str, object]) -> None:
        await self._bus.publish(check_channel(check_id), _wire(type, data))

    async def latest(self, check_id: str, type: str) -> Mapping[str, object] | None:
        of_type = await self.all_of(check_id, type)
        return of_type[-1] if of_type else None

    async def all_of(self, check_id: str, type: str) -> list[Mapping[str, object]]:
        return [event.data for event in await self._store.list(check_id, 0) if event.type == type]

    async def since(self, check_id: str, type: str, after: str) -> list[Mapping[str, object]]:
        events = await self._store.list(check_id, 0)
        start = max((i for i, event in enumerate(events) if event.type == after), default=-1)
        return [event.data for event in events[start + 1 :] if event.type == type]


class HeldEventSink:
    """An EventSink that keeps the events emitted through it until release, which emits them in
    order through the sink it wraps. A save made in the person's name runs on it, so the events
    of the save follow the person's message in the log, as the conversation shows them.

    Reads and live-only events go straight to the wrapped sink, so code that runs on a held sink
    must not read back an event it emitted."""

    def __init__(self, sink: EventSink) -> None:
        self._sink = sink
        # Each held event as emit's arguments: check ID, type, data.
        self._held: list[tuple[str, str, Mapping[str, object]]] = []

    async def emit(self, check_id: str, type: str, data: Mapping[str, object]) -> None:
        self._held.append((check_id, type, data))

    async def release(self) -> None:
        held, self._held = self._held, []
        for check_id, type, data in held:
            await self._sink.emit(check_id, type, data)

    async def publish_live(self, check_id: str, type: str, data: Mapping[str, object]) -> None:
        await self._sink.publish_live(check_id, type, data)

    async def latest(self, check_id: str, type: str) -> Mapping[str, object] | None:
        return await self._sink.latest(check_id, type)

    async def all_of(self, check_id: str, type: str) -> list[Mapping[str, object]]:
        return await self._sink.all_of(check_id, type)

    async def since(self, check_id: str, type: str, after: str) -> list[Mapping[str, object]]:
        return await self._sink.since(check_id, type, after)


def _wire(type: str, data: Mapping[str, object]) -> dict[str, Any]:
    return {"type": type, "data": dict(data)}
