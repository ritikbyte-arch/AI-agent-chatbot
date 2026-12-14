"""The user's HIS access (role + authorized screens) is checked once and reused, so chat does not wait on HIS."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from his_ai.access_cache import AccessCache
from his_ai.his_adapter import HisAuthError, MenuPage, ResolvedScope


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class FakeHis:
    def __init__(self) -> None:
        self.calls: list[tuple[int, int, str]] = []
        self.routes = {"vendor-master": MenuPage("vendor-master", "Medical Vendor Master")}
        self.fail: Exception | None = None
        self.delay = 0.0

    async def resolve(self, branch_id: int, role_id: int, token: str) -> ResolvedScope:
        self.calls.append((branch_id, role_id, token))
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise self.fail
        return ResolvedScope(branch_id=branch_id, role_id=role_id, token=token, authorized_routes=dict(self.routes))


def _cache(his: FakeHis, clock: Clock, **kwargs: float) -> AccessCache:
    return AccessCache(his.resolve, clock=clock, **kwargs)  # type: ignore[arg-type]


def test_access_checked_once_is_reused_while_fresh():
    async def run() -> None:
        his, clock = FakeHis(), Clock()
        cache = _cache(his, clock)
        first = await cache.get(1, 2, "Bearer a")
        clock.now += 59
        again = await cache.get(1, 2, "Bearer a")
        assert again is first and len(his.calls) == 1
    asyncio.run(run())


def test_older_access_is_used_at_once_and_refreshed_from_his_in_the_background():
    async def run() -> None:
        his, clock = FakeHis(), Clock()
        cache = _cache(his, clock)
        old = await cache.get(1, 2, "Bearer a")
        clock.now += 120
        his.routes = {}  # the role lost Vendor Master in HIS
        served = await cache.get(1, 2, "Bearer a")
        assert served is old  # no wait on HIS
        await cache.settle()
        assert len(his.calls) == 2
        assert (await cache.get(1, 2, "Bearer a")).authorized_routes == {}
    asyncio.run(run())


def test_access_too_old_or_missing_is_checked_with_his_before_answering():
    async def run() -> None:
        his, clock = FakeHis(), Clock()
        cache = _cache(his, clock)
        await cache.get(1, 2, "Bearer a")
        clock.now += 601
        his.fail = HisAuthError(403, "HIS_ROLE_REQUIRED")
        with pytest.raises(HisAuthError):
            await cache.get(1, 2, "Bearer a")
    asyncio.run(run())


def test_writes_always_check_with_his():
    async def run() -> None:
        his, clock = FakeHis(), Clock()
        cache = _cache(his, clock)
        await cache.get(1, 2, "Bearer a")
        await cache.get(1, 2, "Bearer a", fresh=True)
        await cache.get(1, 2, "Bearer a", fresh=True)
        assert len(his.calls) == 3
    asyncio.run(run())


def test_each_login_branch_and_role_has_its_own_entry():
    async def run() -> None:
        his, clock = FakeHis(), Clock()
        cache = _cache(his, clock)
        a = await cache.get(1, 2, "Bearer a")
        b = await cache.get(1, 2, "Bearer b")
        c = await cache.get(1, 3, "Bearer a")
        d = await cache.get(2, 2, "Bearer a")
        assert len({id(a), id(b), id(c), id(d)}) == 4 and len(his.calls) == 4
        assert b.token == "Bearer b"
    asyncio.run(run())


def test_simultaneous_questions_share_one_his_check():
    async def run() -> None:
        his, clock = FakeHis(), Clock()
        his.delay = 0.05
        cache = _cache(his, clock)
        scopes = await asyncio.gather(*(cache.get(1, 2, "Bearer a") for _ in range(5)))
        assert len(his.calls) == 1 and all(s is scopes[0] for s in scopes)
    asyncio.run(run())


def test_a_refresh_his_refuses_removes_the_access_at_once():
    async def run() -> None:
        his, clock = FakeHis(), Clock()
        cache = _cache(his, clock)
        await cache.get(1, 2, "Bearer a")
        clock.now += 120
        his.fail = HisAuthError(401, "HIS_SESSION_EXPIRED")
        await cache.get(1, 2, "Bearer a")
        await cache.settle()
        with pytest.raises(HisAuthError):
            await cache.get(1, 2, "Bearer a")  # not served from the cache any more
    asyncio.run(run())


def test_a_refresh_that_cannot_reach_his_keeps_the_last_access_until_it_is_too_old():
    async def run() -> None:
        his, clock = FakeHis(), Clock()
        cache = _cache(his, clock)
        old = await cache.get(1, 2, "Bearer a")
        clock.now += 120
        his.fail = TimeoutError()
        assert await cache.get(1, 2, "Bearer a") is old
        await cache.settle()
        assert await cache.get(1, 2, "Bearer a") is old
        clock.now += 600
        with pytest.raises(TimeoutError):
            await cache.get(1, 2, "Bearer a")
    asyncio.run(run())


def test_logout_forgets_every_entry_of_that_login():
    async def run() -> None:
        his, clock = FakeHis(), Clock()
        cache = _cache(his, clock)
        await cache.get(1, 2, "Bearer a")
        await cache.get(1, 3, "Bearer a")
        await cache.get(1, 2, "Bearer b")
        cache.forget("Bearer a")
        await cache.get(1, 2, "Bearer a")
        await cache.get(1, 2, "Bearer b")
        assert len(his.calls) == 4  # "a" checked again, "b" still cached
    asyncio.run(run())


def test_the_cache_stays_bounded_and_keeps_no_plain_tokens_in_its_keys():
    async def run() -> None:
        his, clock = FakeHis(), Clock()
        cache = _cache(his, clock, max_entries=3)
        for i in range(5):
            clock.now += 1
            await cache.get(1, 2, f"Bearer secret-{i}")
        assert len(cache) == 3
        assert not any("secret" in key for key in cache)
    asyncio.run(run())


# ---------------- Through the app ----------------

def _counting(transport: httpx.MockTransport) -> tuple[httpx.MockTransport, list[str]]:
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return transport.handle_request(request)

    return httpx.MockTransport(handler), paths


def _role_checks(paths: list[str]) -> int:
    return sum(path.endswith("/User/getUserRoles") for path in paths)


def test_login_warms_access_and_chat_then_needs_no_his_role_check():
    from fastapi.testclient import TestClient

    from tests.test_agent_loop import FakeChatModel, app_with
    from tests.test_vendor_tools import STORE_KEEPER, _app_transport

    transport, paths = _counting(_app_transport([]))
    with TestClient(app_with(FakeChatModel(["x"]), transport)) as client:
        warm = client.post("/internal/workspace/access/warm", headers=STORE_KEEPER, json={"branchId": 1, "roleId": 5101})
        assert warm.status_code == 200 and warm.json() == {"ready": True, "screens": 2}
        for question in ("show all vendors", "show vendor 12", "GSTIN of Kashi Medicos"):
            res = client.post("/internal/workspace/chat", headers=STORE_KEEPER,
                              json={"branchId": 1, "roleId": 5101, "query": question})
            assert res.status_code == 200
        assert _role_checks(paths) == 1  # the warm-up only

        # Confirming a change always asks HIS again, cached access or not.
        card = client.post("/internal/workspace/chat", headers=STORE_KEEPER,
                           json={"branchId": 1, "roleId": 5101, "query": "delete vendor SRP Group"}).json()
        preview = card["approvalPreview"]
        client.post("/internal/workspace/approvals/confirm", headers=STORE_KEEPER,
                    json={"branchId": 1, "roleId": 5101, "approvalId": preview["approvalId"],
                          "nonce": preview["nonce"], "confirmation": True})
        assert _role_checks(paths) == 2

        # Logout forgets it: the next question checks with HIS again.
        assert client.post("/internal/workspace/access/forget", headers=STORE_KEEPER).json() == {"forgotten": True}
        client.post("/internal/workspace/chat", headers=STORE_KEEPER,
                    json={"branchId": 1, "roleId": 5101, "query": "show all vendors"})
        assert _role_checks(paths) == 3


def test_a_login_his_rejects_is_never_cached():
    from fastapi.testclient import TestClient

    from tests.test_agent_loop import FakeChatModel, app_with
    from tests.test_vendor_tools import _app_transport

    transport, paths = _counting(_app_transport([]))
    bad = {"Authorization": "Bearer not-a-session"}
    with TestClient(app_with(FakeChatModel(["x"]), transport)) as client:
        for _ in range(2):
            warm = client.post("/internal/workspace/access/warm", headers=bad, json={"branchId": 1, "roleId": 5101})
            assert warm.status_code in (401, 403)
            res = client.post("/internal/workspace/chat", headers=bad, json={"branchId": 1, "roleId": 5101, "query": "hi"})
            assert res.status_code in (401, 403)
    assert _role_checks(paths) == 4
