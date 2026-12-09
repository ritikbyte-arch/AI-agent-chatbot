"""Fair, bounded FIFO queue in front of the model server.

``capacity`` requests run at once; up to ``max_waiting`` more wait in arrival order for at most ``wait_timeout``
seconds. Anything beyond that is rejected at once with ``ModelBusy``, so a slow model cannot pile up unbounded work.
A released slot is handed directly to the oldest waiter, so newcomers can never overtake the queue.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager


class ModelBusy(RuntimeError):
    pass


class ModelQueue:
    def __init__(self, capacity: int, max_waiting: int, wait_timeout: float):
        if not 1 <= capacity <= 16 or not 0 <= max_waiting <= 256 or not 0 < wait_timeout <= 600:
            raise ValueError("Invalid model queue limits.")
        self.capacity = capacity
        self.max_waiting = max_waiting
        self.wait_timeout = wait_timeout
        self.active = 0
        self._waiters: deque[asyncio.Future[None]] = deque()

    @property
    def waiting(self) -> int:
        return len(self._waiters)

    @asynccontextmanager
    async def slot(self, on_wait: Callable[[int], None] | None = None) -> AsyncIterator[None]:
        await self._acquire(on_wait)
        try:
            yield
        finally:
            self._release()

    @asynccontextmanager
    async def try_slot(self) -> AsyncIterator[None]:
        """A slot only if one is free right now and nobody is waiting; otherwise ``ModelBusy`` at once.

        For best-effort background work (prompt-cache warm-up) that must never delay a user's request.
        """
        if self.active >= self.capacity or self._waiters:
            raise ModelBusy
        self.active += 1
        try:
            yield
        finally:
            self._release()

    async def _acquire(self, on_wait: Callable[[int], None] | None) -> None:
        if self.active < self.capacity and not self._waiters:
            self.active += 1
            return
        if len(self._waiters) >= self.max_waiting:
            raise ModelBusy
        ticket: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._waiters.append(ticket)
        if on_wait is not None:
            on_wait(len(self._waiters))
        try:
            await asyncio.wait_for(asyncio.shield(ticket), self.wait_timeout)
        except BaseException as exc:
            if ticket.done() and not ticket.cancelled():
                self._release()  # the slot was handed over just as we gave up: pass it on
            else:
                ticket.cancel()
                self._waiters.remove(ticket)
            if isinstance(exc, TimeoutError):
                raise ModelBusy from exc
            raise

    def _release(self) -> None:
        while self._waiters:
            ticket = self._waiters.popleft()
            if not ticket.done():
                ticket.set_result(None)  # hand the slot over; ``active`` is unchanged
                return
        self.active -= 1
