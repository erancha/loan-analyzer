"""The database sessions the Postgres repositories write and read through, and the transaction
that joins several of their calls into one save.

- Sessions: a session per repository call, or the open transaction's session for every call
  made inside it
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


class Sessions:
    """Hands each repository call its database session. Outside a transaction a call gets a
    session of its own, committed when a writing call ends. Inside transaction(), every call of
    the same task gets the transaction's one session, so what they write is committed together
    when the block ends and rolled back together when it raises.

    A transaction belongs to the task that opened it and the tasks it starts, so code inside it
    must make its repository calls one after another, never at once."""

    def __init__(self, maker: async_sessionmaker[AsyncSession]) -> None:
        self._maker = maker
        # The open transaction's session in this task; None outside a transaction.
        self._open: ContextVar[AsyncSession | None] = ContextVar("open_session", default=None)

    @asynccontextmanager
    async def __call__(self) -> AsyncIterator[AsyncSession]:
        """A session to read through."""
        joined = self._open.get()
        if joined is not None:
            yield joined
            return
        async with self._maker() as session:
            yield session

    @asynccontextmanager
    async def begin(self) -> AsyncIterator[AsyncSession]:
        """A session to write through. Inside a transaction the writes are sent to the database
        when the block ends, and rows read earlier are read again on their next use, so a later
        call of the transaction sees them as written."""
        joined = self._open.get()
        if joined is None:
            async with self._maker.begin() as session:
                yield session
            return
        yield joined
        await joined.flush()
        joined.expire_all()

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        """One save of everything the repositories write inside the block. A transaction opened
        inside another joins it."""
        if self._open.get() is not None:
            yield
            return
        async with self._maker.begin() as session:
            opened = self._open.set(session)
            try:
                yield
            finally:
                self._open.reset(opened)
