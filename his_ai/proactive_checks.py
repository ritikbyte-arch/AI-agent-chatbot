"""Live checks behind the panel-open summary: cached, shared, time-boxed and gentle on HIS.

HisWebApi's controllers are synchronous, so each slow stock search holds a server thread until SQL finishes, even after
the agent has stopped waiting. The summary used to fire every check at once (six HIS requests, 36 s) each time the
panel opened, and the user's first question then failed its role check with a 503 (UI test 2026-12-09). Here:

* results are kept per user (scope partition key) for ``ttl`` seconds, so reopening the panel costs HIS nothing;
* opens that arrive while a run is in flight share it;
* the caller waits at most ``budget`` seconds and gets the checks that have finished; the rest finish in the
  background and are there on the next open;
* at most ``concurrency`` checks reach HIS at once, in the order given (slowest last).

Only the checks' aggregated tool results are kept, in memory, never written to disk.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

RunCheck = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass
class _Entry:
    results: dict[str, dict[str, Any]] = field(default_factory=dict)
    finished_at: float | None = None
    task: asyncio.Task[None] | None = None


class ProactiveChecks:
    def __init__(self, *, ttl: float = 300.0, budget: float = 5.0, concurrency: int = 2, max_entries: int = 256,
                 clock: Callable[[], float] = time.monotonic):
        if not 0 < ttl <= 3600 or not 0 < budget <= 60 or not 1 <= concurrency <= 8 or not 1 <= max_entries <= 10_000:
            raise ValueError("Invalid proactive check limits.")
        self.ttl = ttl
        self.budget = budget
        self.concurrency = concurrency
        self.max_entries = max_entries
        self._clock = clock
        self._entries: dict[str, _Entry] = {}

    async def results(self, key: str, checks: list[tuple[str, dict[str, Any]]], run: RunCheck) -> dict[str, dict[str, Any]]:
        """Tool data by check name for the checks that succeeded (finished ones only when the budget runs out)."""
        entry = self._entries.get(key)
        if entry is not None and entry.finished_at is not None and self._clock() - entry.finished_at < self.ttl:
            return dict(entry.results)
        if entry is None or entry.task is None:
            entry = self._start(key, checks, run)
        assert entry.task is not None
        try:
            await asyncio.wait_for(asyncio.shield(entry.task), self.budget)
        except TimeoutError:
            pass  # the run carries on in the background and fills the cache
        return dict(entry.results)

    def _start(self, key: str, checks: list[tuple[str, dict[str, Any]]], run: RunCheck) -> _Entry:
        self._evict()
        entry = _Entry()
        self._entries[key] = entry
        gate = asyncio.Semaphore(self.concurrency)

        async def one(name: str, args: dict[str, Any]) -> None:
            async with gate:
                try:
                    item = await run(name, args)
                # Same as the previous gather(return_exceptions=True): a failed check is left out, never read as
                # "nothing to report", and never breaks the panel.
                except Exception:  # noqa: BLE001
                    return
            if isinstance(item, dict) and item.get("ok"):
                entry.results[name] = item.get("data") or {}

        async def run_all() -> None:
            try:
                await asyncio.gather(*(one(name, args) for name, args in checks))
            finally:
                entry.finished_at = self._clock()
                entry.task = None

        entry.task = asyncio.create_task(run_all())
        return entry

    def _evict(self) -> None:
        now = self._clock()
        for key in [k for k, e in self._entries.items() if e.finished_at is not None and now - e.finished_at >= self.ttl]:
            del self._entries[key]
        while len(self._entries) >= self.max_entries:
            oldest = next((k for k, e in self._entries.items() if e.task is None), None)
            if oldest is None:
                break
            del self._entries[oldest]
