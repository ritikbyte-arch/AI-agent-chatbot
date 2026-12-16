"""Live Gemini smoke test with a fixed synthetic bill. No HIS records, write tools or model-selected URLs."""
import asyncio
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from his_ai.agent_loop import assistant_message, tool_definitions, tool_message
from his_ai.his_adapter import HisPlatformAdapter, ResolvedScope
from his_ai.mcp_tools import EnterpriseMcpRegistry
from his_ai.operation_log import operation, select_provider
from his_ai.providers import ProviderManager
from his_ai.workspace_store import WorkspaceStore


class Settings:
    load_ai_providers = WorkspaceStore.load_ai_providers

    def __init__(self, db):
        self.db = db


async def check(manager):
    with operation("calculator.evaluation"):
        select_provider("gemini", "")
        candidate = manager.evaluation_client("gemini")
        select_provider(candidate.provider, candidate.model_name)
        registry = EnterpriseMcpRegistry(HisPlatformAdapter(5257))
        scope = ResolvedScope(branch_id=1, role_id=7, token="synthetic", is_admin=False, authorized_routes={})
        spec = registry.get_spec("calculate_his_values")
        if not spec or not registry.is_permitted(spec, scope):
            raise PermissionError()
        tools = tool_definitions([spec])[:1]
        messages = [
            {"role": "system", "content": "Use the billing_line calculator tool first. Then reply with the balance due as a single number."},
            {"role": "user", "content": "Synthetic bill. Quantity 3, rate 120, discount 10 percent, already paid 24. What is due?"},
        ]
        with operation("model.select_tool"):
            turn = await candidate.client.chat(messages, tools)
            call, = turn.tool_calls
            if call.name != spec.name or call.error or call.arguments != {
                "formula_type": "billing_line", "params": {"qty": 3, "rate": 120, "discount_per": 10, "paid_amount": 24}
            }:
                raise ValueError("Unexpected tool selection or arguments")
        result = await registry.execute_read_or_calc(spec.name, call.arguments, scope)
        if not result.get("ok") or result["data"]["result"]["balance_due"] != 300:
            raise ValueError("Calculator check failed")
        messages.extend([assistant_message(turn.content or "", turn.tool_calls), tool_message(call, result)])
        with operation("model.final_answer"):
            final = await candidate.client.chat(messages, [])
            if final.tool_calls or float(final.content.strip()) != 300:
                raise ValueError("Answer mismatch")
        print("PASS Gemini selected the billing calculator and returned the verified balance of 300.")


if __name__ == "__main__":
    try:
        secret = os.getenv("AI_WORKSPACE_SECRET")
        if not secret:
            secret = next(line.partition("=")[2].strip().strip("\"'") for line in
                          (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines()
                          if line.startswith("AI_WORKSPACE_SECRET="))
        with closing(sqlite3.connect((ROOT / "state/his-workspace.sqlite3").as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            manager = ProviderManager(Settings(db), secret=secret, local_base_url=None, local_model="local", timeout=30)
            asyncio.run(asyncio.wait_for(check(manager), timeout=65))
    except Exception as exc:
        print("Calculator test stopped", type(exc).__name__)
        sys.exit(1)
