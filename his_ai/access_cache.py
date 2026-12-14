"""The user's HIS access (role + authorized screens), checked with HIS once and reused for chat.

Every chat request used to ask HIS for the user's roles and menu (2-3 calls) before answering, and again after; once
the role call took 20.6 s, so the answer waited that long (live test 2026-12-11). The owner asked for access to be
checked at login and kept for fast use (2026-12-11). Rules:

* Only HIS decides access: this caches what ``HisPlatformAdapter.resolve_scope`` returned, nothing from the browser.
* Fresh (< ``fresh_s``): reused as is. Older (< ``max_age_s``): reused at once and refreshed from HIS in the
  background. Too old or missing: checked with HIS before answering.
* A refresh HIS refuses (role removed, session ended) deletes the entry at once; one that cannot reach HIS keeps the
  last answer until it is too old.
* Writes and admin changes pass ``fresh=True`` and always ask HIS, so a removed permission stops them immediately;
  read-only chat sees it within ``fresh_s`` (owner decision 2026-12-11).
* Memory only, bounded, keyed by a SHA-256 of the login token (never the token itself) plus branch and role.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import time
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass
from functools import partial

from .his_adapter import HisAuthError, ResolvedScope

Resolve = Callable[[int, int, str], Awaitable[ResolvedScope]]

FRESH_S = 60.0
MAX_AGE_S = 600.0
MAX_ENTRIES = 512


@dataclass
class _Entry:
    scope: ResolvedScope
    checked_at: float


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class AccessCache:
    def __init__(self, resolve: Resolve, *, fresh_s: float = FRESH_S, max_age_s: float = MAX_AGE_S,
                 max_entries: int = MAX_ENTRIES, clock: Callable[[], float] = time.monotonic) -> None:
        self._resolve = resolve
        self._fresh_s = fresh_s
        self._max_age_s = max_age_s
        self._max_entries = max_entries
        self._clock = clock
        self._entries: dict[str, _Entry] = {}
        self._inflight: dict[str, asyncio.Task[ResolvedScope]] = {}
        self._background: set[asyncio.Task[None]] = set()

    def __len__(self) -> int:
        return len(self._entries)

    def __iter__(self) -> Iterator[str]:
        """Cache keys (token hashes, never tokens)."""
        return iter(self._entries)

    @staticmethod
    def _key(branch_id: int, role_id: int, token: str) -> str:
        return f"{_token_hash(token)}:{branch_id}:{role_id}"

    async def get(self, branch_id: int, role_id: int, token: str, *, fresh: bool = False) -> ResolvedScope:
        """The user's access; ``fresh=True`` (writes, admin) always checks with HIS."""
        key = self._key(branch_id, role_id, token)
        entry = None if fresh else self._entries.get(key)
        if entry is not None:
            age = self._clock() - entry.checked_at
            if age < self._fresh_s:
                return entry.scope
            if age < self._max_age_s:
                self._refresh_in_background(key, branch_id, role_id, token)
                return entry.scope
        return await self._check(key, branch_id, role_id, token)

    async def warm(self, branch_id: int, role_id: int, token: str) -> ResolvedScope:
        """Check with HIS now (at login or a role change) so the first question needs no HIS call."""
        return await self.get(branch_id, role_id, token, fresh=True)

    def forget(self, token: str) -> None:
        """Drop every entry of one login (logout)."""
        prefix = f"{_token_hash(token)}:"
        for key in [k for k in self._entries if k.startswith(prefix)]:
            del self._entries[key]

    async def settle(self) -> None:
        """Wait for background refreshes (tests, shutdown)."""
        while self._background:
            await asyncio.gather(*list(self._background), return_exceptions=True)

    async def _check(self, key: str, branch_id: int, role_id: int, token: str) -> ResolvedScope:
        task = self._inflight.get(key)
        if task is None:  # simultaneous requests for one user share one HIS check
            task = asyncio.ensure_future(self._resolve(branch_id, role_id, token))
            self._inflight[key] = task
            task.add_done_callback(partial(self._finish, key))
        return await asyncio.shield(task)

    def _finish(self, key: str, task: asyncio.Task[ResolvedScope]) -> None:
        if self._inflight.get(key) is task:
            del self._inflight[key]
        if task.cancelled():
            return
        error = task.exception()
        if error is None:
            self._store(key, task.result())
        elif isinstance(error, HisAuthError):
            self._entries.pop(key, None)  # HIS refused: never serve this access again

    def _store(self, key: str, scope: ResolvedScope) -> None:
        self._entries.pop(key, None)
        self._entries[key] = _Entry(scope, self._clock())
        while len(self._entries) > self._max_entries:
            del self._entries[next(iter(self._entries))]  # oldest check first

    def _refresh_in_background(self, key: str, branch_id: int, role_id: int, token: str) -> None:
        if key in self._inflight:
            return

        async def refresh() -> None:
            with contextlib.suppress(Exception):  # the outcome is applied by _finish; a failure keeps the entry
                await self._check(key, branch_id, role_id, token)

        job = asyncio.ensure_future(refresh())
        self._background.add(job)
        job.add_done_callback(self._background.discard)
