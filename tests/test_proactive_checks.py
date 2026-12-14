"""Opening the assistant must not flood HIS or make the user's first question fail.

HisWebApi's controllers are synchronous: each slow stock search holds a server thread until SQL finishes, even after
the agent stops waiting. The panel-open summary used to run six at once (36 s), and the first chat's role check timed
out behind them with a 503 (UI test 2026-12-09).
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from his_ai.proactive_checks import ProactiveChecks

CHECKS = [("get_dashboard_summary", {}), ("get_billing_and_dues", {}), ("get_ipd_beds_and_admissions", {}),
          ("get_pharmacy_stock_and_expiry", {"search": ""})]


class FakeHis:
    def __init__(self, delays: dict[str, float] | None = None):
        self.delays = delays or {}
        self.calls: list[str] = []
        self.running = 0
        self.peak = 0

    async def run(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(name)
        self.running += 1
        self.peak = max(self.peak, self.running)
        try:
            await asyncio.sleep(self.delays.get(name, 0.01))
            return {"ok": True, "data": {"from": name}}
        finally:
            self.running -= 1


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_reopening_within_the_cache_time_never_asks_his_again():
    async def scenario():
        his, clock = FakeHis(), Clock()
        checks = ProactiveChecks(ttl=300, budget=2, clock=clock)
        first = await checks.results("user-a", CHECKS, his.run)
        clock.now += 299
        second = await checks.results("user-a", CHECKS, his.run)
        assert first == second and set(first) == {name for name, _ in CHECKS}
        assert len(his.calls) == 4
        clock.now += 2  # past the cache time: fresh numbers
        await checks.results("user-a", CHECKS, his.run)
        assert len(his.calls) == 8
    asyncio.run(scenario())


def test_two_panels_opening_together_share_one_run():
    async def scenario():
        his = FakeHis({"get_pharmacy_stock_and_expiry": 0.2})
        checks = ProactiveChecks(budget=2)
        a, b = await asyncio.gather(checks.results("user-a", CHECKS, his.run), checks.results("user-a", CHECKS, his.run))
        assert a == b and len(his.calls) == 4
    asyncio.run(scenario())


def test_users_never_share_results():
    async def scenario():
        his = FakeHis()
        checks = ProactiveChecks(budget=2)
        await checks.results("user-a", CHECKS, his.run)
        await checks.results("user-b", CHECKS[:1], his.run)
        assert len(his.calls) == 5
    asyncio.run(scenario())


def test_at_most_two_his_checks_run_at_once_and_the_slowest_goes_last():
    async def scenario():
        his = FakeHis({name: 0.05 for name, _ in CHECKS})
        await ProactiveChecks(budget=2).results("user-a", CHECKS, his.run)
        assert his.peak == 2
        assert his.calls[-1] == "get_pharmacy_stock_and_expiry"
    asyncio.run(scenario())


def test_a_slow_check_does_not_hold_the_panel_and_fills_the_cache_later():
    async def scenario():
        his = FakeHis({"get_pharmacy_stock_and_expiry": 0.4})
        checks = ProactiveChecks(budget=0.15)
        started = asyncio.get_running_loop().time()
        partial = await checks.results("user-a", CHECKS, his.run)
        assert asyncio.get_running_loop().time() - started < 0.3
        assert "get_dashboard_summary" in partial and "get_pharmacy_stock_and_expiry" not in partial
        await asyncio.sleep(0.4)  # the stock check finishes in the background
        full = await checks.results("user-a", CHECKS, his.run)
        assert "get_pharmacy_stock_and_expiry" in full
        assert his.calls.count("get_pharmacy_stock_and_expiry") == 1
    asyncio.run(scenario())


def test_failed_checks_are_left_out_not_cached_as_empty():
    async def scenario():
        async def run(name: str, args: dict[str, Any]) -> dict[str, Any]:
            if name == "get_billing_and_dues":
                raise TimeoutError
            return {"ok": name != "get_ipd_beds_and_admissions", "data": {"from": name}}
        results = await ProactiveChecks(budget=2).results("user-a", CHECKS, run)
        assert set(results) == {"get_dashboard_summary", "get_pharmacy_stock_and_expiry"}
    asyncio.run(scenario())


@pytest.mark.parametrize("kwargs", [{"ttl": 0}, {"budget": 0}, {"concurrency": 0}, {"max_entries": 0}])
def test_invalid_limits_are_rejected(kwargs):
    with pytest.raises(ValueError):
        ProactiveChecks(**kwargs)


def test_reopening_the_panel_reuses_the_live_checks_end_to_end():
    import httpx
    from fastapi.testclient import TestClient
    from test_enterprise_agent import build_his_mock

    from his_ai.native_workspace import create_app

    base = build_his_mock()
    searches: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/Store/searchSaleItem"):
            searches.append(request.url.params.get("search", ""))
        return base.handle_request(request)

    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=httpx.MockTransport(handler))
    url = "/internal/workspace/proactive?branchId=1&roleId=5101&route=stock-receiving&language=en"
    with TestClient(app) as client:
        first = client.get(url, headers={"Authorization": "Bearer valid-pharmacist"}).json()
        count = len(searches)
        second = client.get(url, headers={"Authorization": "Bearer valid-pharmacist"}).json()
    assert count > 0 and len(searches) == count  # the second open asked HIS for nothing
    assert first["insights"] == second["insights"]
    assert any(i["id"] == "pharmacy-expiry" for i in second["insights"])
