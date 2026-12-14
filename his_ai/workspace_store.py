"""Isolated SQLite store for native HIS workspace conversations, approvals, tool overrides, and audit logs."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

from .memory import MAX_MEMORIES, MAX_MEMORY_CHARS
from .phi import redact_text

_CANCELLED = "cancelled:"  # stage prefix of a workflow the user cancelled; the rest is the stage it stopped at


# Provider labels of a model-written chat answer (native_workspace: "private" = the local model).
MODEL_PROVIDERS = frozenset({"private", "gemini", "openai", "anthropic", "claude", "groq"})

def scope_partition_key(token: str, branch_id: int, role_id: int) -> str:
    """Derive a stable per-user/branch/role partition key from a HIS-verified JWT without storing the raw token."""
    raw = token.removeprefix("Bearer ").strip()
    # Without a readable user claim, fall back to the token itself so two users can never share a partition.
    sub = hashlib.sha256(raw.encode()).hexdigest()[:16]
    hosp = "0"
    parts = raw.split(".")
    if len(parts) == 3:
        try:
            padded = parts[1] + "=" * (-len(parts[1]) % 4)
            claims = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
            if isinstance(claims, dict):
                user = claims.get("userId") or claims.get("sub") or claims.get("userName")
                if user:
                    sub = str(user)
                hosp = str(claims.get("hospId") or "0")
        except (ValueError, UnicodeDecodeError, TypeError):
            pass  # keep the token-hash partition
    digest = hashlib.sha256(f"{hosp}:{sub}:{branch_id}:{role_id}".encode()).hexdigest()[:24]
    return f"his-{digest}"


class WorkspaceStore:
    def __init__(self, path: Path | str, secret: str):
        self.path = Path(path)
        self.secret = secret
        is_memory = str(path) == ":memory:"
        if not is_memory:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(":memory:" if is_memory else self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self._init_schema(is_memory=is_memory)

    def _init_schema(self, *, is_memory: bool = False) -> None:
        wal = "" if is_memory else "PRAGMA journal_mode = WAL;\n"
        self.db.executescript(wal + """
            CREATE TABLE IF NOT EXISTS workspace_conversations (
                id TEXT PRIMARY KEY,
                scope_key TEXT NOT NULL,
                branch_id INTEGER NOT NULL,
                role_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS workspace_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                metadata_json TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS workspace_approvals (
                id TEXT PRIMARY KEY,
                scope_key TEXT NOT NULL,
                branch_id INTEGER NOT NULL,
                role_id INTEGER NOT NULL,
                tool_name TEXT NOT NULL,
                arguments_json TEXT NOT NULL,
                argument_sha256 TEXT NOT NULL,
                nonce_hash TEXT NOT NULL,
                summary TEXT NOT NULL,
                risk TEXT NOT NULL,
                status TEXT NOT NULL,
                expires_at INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                receipt_json TEXT
            );
            CREATE TABLE IF NOT EXISTS workspace_audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scope_key TEXT NOT NULL,
                branch_id INTEGER NOT NULL,
                role_id INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                intent TEXT NOT NULL,
                tools_json TEXT NOT NULL,
                provider TEXT NOT NULL,
                outcome TEXT NOT NULL,
                latency_ms INTEGER NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS workspace_tool_overrides (
                tool_name TEXT PRIMARY KEY,
                enabled INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS workspace_ai_providers (
                provider TEXT PRIMARY KEY,
                model TEXT NOT NULL DEFAULT '',
                key_cipher BLOB,
                key_hint TEXT NOT NULL DEFAULT '',
                updated_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS workspace_ai_settings (
                name TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS workspace_branch_settings (
                branch_id INTEGER PRIMARY KEY,
                writes_enabled INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS workspace_workflow_states (
                conversation_id TEXT PRIMARY KEY,
                scope_key TEXT NOT NULL,
                workflow_name TEXT NOT NULL,
                target_route TEXT NOT NULL,
                collected_json TEXT NOT NULL,
                missing_json TEXT NOT NULL,
                stage TEXT NOT NULL,
                updated_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS workspace_activity_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scope_key TEXT NOT NULL,
                branch_id INTEGER NOT NULL,
                role_id INTEGER NOT NULL,
                route TEXT NOT NULL,
                event_type TEXT NOT NULL,
                detail TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS workspace_user_memory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scope_key TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_user_memory_scope ON workspace_user_memory(scope_key, id);
            CREATE TABLE IF NOT EXISTS workspace_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scope_key TEXT NOT NULL,
                branch_id INTEGER NOT NULL,
                role_id INTEGER NOT NULL,
                route TEXT NOT NULL,
                intent TEXT NOT NULL,
                question_summary TEXT NOT NULL,
                rating TEXT NOT NULL,
                note TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );
        """)
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    # ---------------- Conversations ----------------

    def create_conversation(self, scope_key: str, branch_id: int, role_id: int, title: str = "New conversation") -> str:
        conv_id = str(uuid4())
        now = int(time.time())
        self.db.execute(
            "INSERT INTO workspace_conversations(id, scope_key, branch_id, role_id, title, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (conv_id, scope_key, branch_id, role_id, title[:120], now, now),
        )
        self.db.commit()
        return conv_id

    def ensure_conversation(self, conv_id: str | None, scope_key: str, branch_id: int, role_id: int, title: str) -> str:
        if conv_id:
            row = self.db.execute(
                "SELECT id FROM workspace_conversations WHERE id = ? AND scope_key = ?",
                (conv_id, scope_key),
            ).fetchone()
            if row is not None:
                return conv_id
        return self.create_conversation(scope_key, branch_id, role_id, title=title[:80] or "HIS AI Chat")

    def append_message(self, conv_id: str, scope_key: str, role: str, content: str, metadata: dict[str, Any] | None = None) -> None:
        now = int(time.time())
        row = self.db.execute(
            "SELECT title FROM workspace_conversations WHERE id = ? AND scope_key = ?",
            (conv_id, scope_key),
        ).fetchone()
        if row is None:
            return
        self.db.execute(
            "INSERT INTO workspace_messages(conversation_id, role, content, metadata_json, created_at) VALUES (?, ?, ?, ?, ?)",
            (conv_id, role, content, json.dumps(metadata or {}, ensure_ascii=False), now),
        )
        if role == "user" and row["title"] in ("New conversation", "HIS AI Chat"):
            self.db.execute(
                "UPDATE workspace_conversations SET title = ?, updated_at = ? WHERE id = ?",
                (content.strip()[:80], now, conv_id),
            )
        else:
            self.db.execute("UPDATE workspace_conversations SET updated_at = ? WHERE id = ?", (now, conv_id))
        self.db.commit()

    def get_history(self, conv_id: str, scope_key: str, limit: int = 12) -> list[dict[str, Any]]:
        row = self.db.execute(
            "SELECT id FROM workspace_conversations WHERE id = ? AND scope_key = ?",
            (conv_id, scope_key),
        ).fetchone()
        if row is None:
            return []
        rows = self.db.execute(
            "SELECT role, content, metadata_json, created_at FROM workspace_messages "
            "WHERE conversation_id = ? ORDER BY id DESC LIMIT ?",
            (conv_id, limit),
        ).fetchall()
        total = self.db.execute(
            "SELECT COUNT(*) FROM workspace_messages WHERE conversation_id = ?", (conv_id,)).fetchone()[0]
        out = []
        # "position" (from the conversation's start) lets the agent keep a history window whose start does not move
        # with every question, so the model server reuses its prompt cache (agent_loop.history_window).
        for position, item in enumerate(reversed(rows), start=total - len(rows)):
            out.append({
                "role": item["role"],
                "content": item["content"],
                "metadata": json.loads(item["metadata_json"]),
                "createdAt": item["created_at"],
                "position": position,
            })
        return out

    def list_conversations(self, scope_key: str, limit: int = 20) -> list[dict[str, Any]]:
        rows = self.db.execute(
            "SELECT id, title, branch_id, role_id, created_at, updated_at FROM workspace_conversations "
            "WHERE scope_key = ? ORDER BY updated_at DESC LIMIT ?",
            (scope_key, limit),
        ).fetchall()
        return [
            {
                "id": r["id"],
                "title": r["title"],
                "branchId": r["branch_id"],
                "roleId": r["role_id"],
                "createdAt": r["created_at"],
                "updatedAt": r["updated_at"],
            }
            for r in rows
        ]

    def delete_conversation(self, conv_id: str, scope_key: str) -> bool:
        cur = self.db.execute(
            "DELETE FROM workspace_conversations WHERE id = ? AND scope_key = ?",
            (conv_id, scope_key),
        )
        if cur.rowcount:
            self.db.execute("DELETE FROM workspace_messages WHERE conversation_id = ?", (conv_id,))
        self.db.commit()
        return cur.rowcount > 0

    # ---------------- Approvals ----------------

    def _sign_nonce(self, approval_id: str, nonce: str) -> str:
        return hmac.new(self.secret.encode(), f"{approval_id}:{nonce}".encode(), hashlib.sha256).hexdigest()

    def create_approval_preview(
        self,
        *,
        scope_key: str,
        branch_id: int,
        role_id: int,
        tool_name: str,
        arguments: dict[str, Any],
        summary: str,
        risk: str,
        ttl_seconds: int = 300,
    ) -> dict[str, Any]:
        approval_id = str(uuid4())
        nonce = secrets.token_urlsafe(24)
        now = int(time.time())
        expires_at = now + ttl_seconds
        canonical = json.dumps(arguments, sort_keys=True, separators=(",", ":"))
        arg_sha = hashlib.sha256(canonical.encode()).hexdigest()
        nonce_hash = self._sign_nonce(approval_id, nonce)
        self.db.execute(
            "INSERT INTO workspace_approvals("
            "id, scope_key, branch_id, role_id, tool_name, arguments_json, argument_sha256, "
            "nonce_hash, summary, risk, status, expires_at, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)",
            (approval_id, scope_key, branch_id, role_id, tool_name, canonical, arg_sha, nonce_hash, summary, risk, expires_at, now),
        )
        self.db.commit()
        return {
            "approvalId": approval_id,
            "nonce": nonce,
            "toolName": tool_name,
            "arguments": arguments,
            "argumentSha256": arg_sha,
            "summary": summary,
            "risk": risk,
            "status": "pending",
            "expiresAt": expires_at,
        }

    def verify_and_claim_approval(
        self,
        *,
        approval_id: str,
        nonce: str,
        scope_key: str,
        branch_id: int,
        role_id: int,
    ) -> tuple[str, dict[str, Any]]:
        row = self.db.execute(
            "SELECT * FROM workspace_approvals WHERE id = ? AND scope_key = ? AND branch_id = ? AND role_id = ?",
            (approval_id, scope_key, branch_id, role_id),
        ).fetchone()
        if row is None:
            return "not_found", {}
        expected = self._sign_nonce(approval_id, nonce)
        if not hmac.compare_digest(row["nonce_hash"], expected):
            return "invalid_nonce", {}
        if row["status"] == "executed" and row["receipt_json"]:
            return "already_executed", json.loads(row["receipt_json"])
        if row["status"] != "pending":
            return "conflict", {}
        if int(time.time()) >= row["expires_at"]:
            self.db.execute("UPDATE workspace_approvals SET status = 'expired' WHERE id = ? AND status = 'pending'", (approval_id,))
            self.db.commit()
            return "expired", {}
        cur = self.db.execute(
            "UPDATE workspace_approvals SET status = 'executing' WHERE id = ? AND status = 'pending'",
            (approval_id,),
        )
        self.db.commit()
        if cur.rowcount != 1:
            return "conflict", {}
        return "claimed", {
            "toolName": row["tool_name"],
            "arguments": json.loads(row["arguments_json"]),
            "summary": row["summary"],
        }

    def reconcile_approval(self, approval_id: str, scope_key: str, nonce: str) -> tuple[str, dict[str, Any]] | None:
        row = self.db.execute(
            "SELECT status, nonce_hash, arguments_json, expires_at, receipt_json "
            "FROM workspace_approvals WHERE id = ? AND scope_key = ?",
            (approval_id, scope_key),
        ).fetchone()
        if row is None or not hmac.compare_digest(row["nonce_hash"], self._sign_nonce(approval_id, nonce)):
            return None
        if row["status"] == "executed" and row["receipt_json"]:
            return "executed", json.loads(row["receipt_json"])
        if row["status"] == "unknown" or (row["status"] == "executing" and int(time.time()) > row["expires_at"] + 30):
            return "unresolved", json.loads(row["arguments_json"])
        return None

    def complete_approval(self, approval_id: str, status: str, receipt: dict[str, Any]) -> None:
        self.db.execute(
            "UPDATE workspace_approvals SET status = ?, receipt_json = ? WHERE id = ?",
            (status, json.dumps(receipt, ensure_ascii=False), approval_id),
        )
        self.db.commit()

    def get_approval(self, approval_id: str, scope_key: str) -> dict[str, Any] | None:
        row = self.db.execute(
            "SELECT id, tool_name, summary, risk, status, expires_at, created_at, receipt_json "
            "FROM workspace_approvals WHERE id = ? AND scope_key = ?",
            (approval_id, scope_key),
        ).fetchone()
        if row is None:
            return None
        return {
            "approvalId": row["id"],
            "toolName": row["tool_name"],
            "summary": row["summary"],
            "risk": row["risk"],
            "status": row["status"],
            "expiresAt": row["expires_at"],
            "createdAt": row["created_at"],
            "receipt": json.loads(row["receipt_json"]) if row["receipt_json"] else None,
        }

    # ---------------- Audit & Admin ----------------

    def record_audit(
        self,
        *,
        scope_key: str,
        branch_id: int,
        role_id: int,
        event_type: str,
        intent: str,
        tools: list[str],
        provider: str,
        outcome: str,
        latency_ms: int,
    ) -> None:
        self.db.execute(
            "INSERT INTO workspace_audit_logs("
            "scope_key, branch_id, role_id, event_type, intent, tools_json, provider, outcome, latency_ms, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (scope_key, branch_id, role_id, event_type, intent, json.dumps(tools), provider, outcome, latency_ms, int(time.time())),
        )
        self.db.commit()

    def quality_summary(self, branch_id: int, *, days: int = 7, slow_ms: int = 10_000) -> dict[str, Any]:
        """Weekly quality numbers for the admin page (doc 29 §6.2 Phase 6): counts and timings only, no question text.

        "Model" answers are the private or cloud model writing the reply; "fallback" is the guide-text answer when the
        model failed or none is configured; everything else was answered by a code desk.
        """
        since = int(time.time()) - days * 86400
        rows = self.db.execute(
            "SELECT event_type, provider, outcome, latency_ms FROM workspace_audit_logs "
            "WHERE branch_id = ? AND created_at >= ? AND event_type IN ('workspace_chat', 'screen_save') "
            "ORDER BY id DESC LIMIT 20000",
            (branch_id, since),
        ).fetchall()
        chats = [r for r in rows if r["event_type"] == "workspace_chat"]
        latencies = sorted(int(r["latency_ms"]) for r in chats)
        fallback = {"local_rag", "local_rag_fallback"}
        model = sum(1 for r in chats if r["provider"] not in fallback and r["provider"] in MODEL_PROVIDERS)
        fell_back = sum(1 for r in chats if r["provider"] in fallback)

        def pct(q: float) -> int | None:
            return latencies[min(len(latencies) - 1, int(q * len(latencies)))] if latencies else None

        outcomes: dict[str, int] = {}
        for r in chats:
            outcomes[r["outcome"]] = outcomes.get(r["outcome"], 0) + 1
        saves: dict[str, int] = {}
        for r in rows:
            if r["event_type"] == "screen_save":
                saves[r["outcome"]] = saves.get(r["outcome"], 0) + 1
        votes = dict(self.db.execute(
            "SELECT rating, COUNT(1) FROM workspace_feedback WHERE branch_id = ? AND created_at >= ? GROUP BY rating",
            (branch_id, since),
        ).fetchall())
        return {
            "days": days,
            "chats": len(chats),
            "answeredByCode": len(chats) - model - fell_back,
            "answeredByModel": model,
            "fallbacks": fell_back,
            "outcomes": outcomes,
            "latencyP50Ms": pct(0.50),
            "latencyP95Ms": pct(0.95),
            "slowAnswers": sum(1 for ms in latencies if ms > slow_ms),
            "screenSaves": saves,
            "feedbackUp": int(votes.get("up", 0)),
            "feedbackDown": int(votes.get("down", 0)),
        }

    def recent_audit_logs(self, limit: int = 50, branch_id: int | None = None) -> list[dict[str, Any]]:
        rows = self.db.execute(
            "SELECT id, scope_key, branch_id, role_id, event_type, intent, tools_json, provider, outcome, latency_ms, created_at "
            "FROM workspace_audit_logs WHERE (? IS NULL OR branch_id = ?) ORDER BY id DESC LIMIT ?",
            (branch_id, branch_id, limit),
        ).fetchall()
        return [
            {
                "id": r["id"],
                "scopeKey": r["scope_key"],
                "branchId": r["branch_id"],
                "roleId": r["role_id"],
                "eventType": r["event_type"],
                "intent": r["intent"],
                "tools": json.loads(r["tools_json"]),
                "provider": r["provider"],
                "outcome": r["outcome"],
                "latencyMs": r["latency_ms"],
                "createdAt": r["created_at"],
            }
            for r in rows
        ]

    def recent_approvals(self, limit: int = 30, branch_id: int | None = None) -> list[dict[str, Any]]:
        rows = self.db.execute(
            "SELECT id, branch_id, role_id, tool_name, summary, risk, status, created_at, expires_at "
            "FROM workspace_approvals WHERE (? IS NULL OR branch_id = ?) ORDER BY created_at DESC LIMIT ?",
            (branch_id, branch_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def set_tool_override(self, tool_name: str, enabled: bool) -> None:
        self.db.execute(
            "INSERT INTO workspace_tool_overrides(tool_name, enabled, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(tool_name) DO UPDATE SET enabled = excluded.enabled, updated_at = excluded.updated_at",
            (tool_name, 1 if enabled else 0, int(time.time())),
        )
        self.db.commit()

    def set_branch_writes(self, branch_id: int, enabled: bool) -> None:
        self.db.execute(
            "INSERT INTO workspace_branch_settings(branch_id, writes_enabled, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(branch_id) DO UPDATE SET writes_enabled = excluded.writes_enabled, updated_at = excluded.updated_at",
            (branch_id, 1 if enabled else 0, int(time.time())),
        )
        self.db.commit()

    def load_branch_writes(self) -> dict[int, bool]:
        rows = self.db.execute("SELECT branch_id, writes_enabled FROM workspace_branch_settings").fetchall()
        return {int(r["branch_id"]): bool(r["writes_enabled"]) for r in rows}

    # ---------------- AI provider settings (API keys are stored encrypted by providers.SecretBox) ----------------

    def save_ai_provider(self, provider: str, model: str, key_cipher: bytes | None, key_hint: str, *,
                         keep_key: bool) -> None:
        if keep_key:
            self.db.execute(
                "INSERT INTO workspace_ai_providers(provider, model, key_hint, updated_at) VALUES (?, ?, '', ?) "
                "ON CONFLICT(provider) DO UPDATE SET model = excluded.model, updated_at = excluded.updated_at",
                (provider, model, int(time.time())),
            )
        else:
            self.db.execute(
                "INSERT INTO workspace_ai_providers(provider, model, key_cipher, key_hint, updated_at) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(provider) DO UPDATE SET model = excluded.model, key_cipher = excluded.key_cipher, "
                "key_hint = excluded.key_hint, updated_at = excluded.updated_at",
                (provider, model, key_cipher, key_hint, int(time.time())),
            )
        self.db.commit()

    def load_ai_providers(self) -> dict[str, dict[str, Any]]:
        rows = self.db.execute("SELECT provider, model, key_cipher, key_hint, updated_at FROM workspace_ai_providers").fetchall()
        return {r["provider"]: {"model": r["model"], "key_cipher": r["key_cipher"], "key_hint": r["key_hint"],
                                "updated_at": r["updated_at"]} for r in rows}

    def set_ai_setting(self, name: str, value: str) -> None:
        self.db.execute(
            "INSERT INTO workspace_ai_settings(name, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (name, value, int(time.time())),
        )
        self.db.commit()

    def get_ai_setting(self, name: str) -> str | None:
        row = self.db.execute("SELECT value FROM workspace_ai_settings WHERE name = ?", (name,)).fetchone()
        return str(row["value"]) if row else None

    def load_tool_overrides(self) -> dict[str, bool]:
        rows = self.db.execute("SELECT tool_name, enabled FROM workspace_tool_overrides").fetchall()
        return {r["tool_name"]: bool(r["enabled"]) for r in rows}

    # ---------------- Multi-Turn Workflow States ----------------

    def get_workflow_state(self, conv_id: str, scope_key: str) -> dict[str, Any] | None:
        row = self.db.execute(
            "SELECT workflow_name, target_route, collected_json, missing_json, stage, updated_at "
            "FROM workspace_workflow_states WHERE conversation_id = ? AND scope_key = ?",
            (conv_id, scope_key),
        ).fetchone()
        # A cancelled form is kept only so it can be resumed; it is not an active workflow.
        if row is None or str(row["stage"]).startswith(_CANCELLED):
            return None
        return {
            "workflow": row["workflow_name"],
            "targetRoute": row["target_route"],
            "collectedFields": json.loads(row["collected_json"]),
            "missingRequiredFields": json.loads(row["missing_json"]),
            "stage": row["stage"],
            "updatedAt": row["updated_at"],
        }

    def save_workflow_state(
        self,
        conv_id: str,
        scope_key: str,
        *,
        workflow: str,
        target_route: str,
        collected_fields: dict[str, Any],
        missing_fields: list[str],
        stage: str,
    ) -> None:
        safe_collected = {
            k: v for k, v in collected_fields.items()
            if "password" not in k.casefold()
        }
        now = int(time.time())
        self.db.execute(
            "INSERT INTO workspace_workflow_states("
            "conversation_id, scope_key, workflow_name, target_route, collected_json, missing_json, stage, updated_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(conversation_id) DO UPDATE SET "
            "workflow_name = excluded.workflow_name, target_route = excluded.target_route, "
            "collected_json = excluded.collected_json, missing_json = excluded.missing_json, "
            "stage = excluded.stage, updated_at = excluded.updated_at "
            "WHERE workspace_workflow_states.scope_key = excluded.scope_key",
            (conv_id, scope_key, workflow, target_route, json.dumps(safe_collected, ensure_ascii=False), json.dumps(missing_fields), stage, now),
        )
        self.db.commit()

    def cancel_workflow_state(self, conv_id: str, scope_key: str) -> None:
        """End the workflow but keep what was collected, so "Resume form" can pick it up again."""
        self.db.execute(
            "UPDATE workspace_workflow_states SET stage = ? || stage, updated_at = ? "
            "WHERE conversation_id = ? AND scope_key = ? AND stage NOT LIKE ?",
            (_CANCELLED, int(time.time()), conv_id, scope_key, f"{_CANCELLED}%"),
        )
        self.db.commit()

    def cancelled_workflow_route(self, conv_id: str, scope_key: str) -> str | None:
        """The screen of this conversation's cancelled workflow, or None when there is none."""
        row = self.db.execute(
            "SELECT target_route FROM workspace_workflow_states "
            "WHERE conversation_id = ? AND scope_key = ? AND stage LIKE ?",
            (conv_id, scope_key, f"{_CANCELLED}%"),
        ).fetchone()
        return None if row is None else str(row["target_route"])

    def resume_workflow_state(self, conv_id: str, scope_key: str) -> bool:
        """Make a cancelled workflow active again where it stopped. True when there was one."""
        cur = self.db.execute(
            "UPDATE workspace_workflow_states SET stage = substr(stage, ?), updated_at = ? "
            "WHERE conversation_id = ? AND scope_key = ? AND stage LIKE ?",
            (len(_CANCELLED) + 1, int(time.time()), conv_id, scope_key, f"{_CANCELLED}%"),
        )
        self.db.commit()
        return cur.rowcount > 0

    def clear_workflow_state(self, conv_id: str, scope_key: str) -> None:
        self.db.execute(
            "DELETE FROM workspace_workflow_states WHERE conversation_id = ? AND scope_key = ?",
            (conv_id, scope_key),
        )
        self.db.commit()

    # ---------------- Live Activity Monitor & Support Feedback Learning ----------------

    def record_activity(
        self,
        *,
        scope_key: str,
        branch_id: int,
        role_id: int,
        route: str,
        event_type: str,
        detail: str,
    ) -> None:
        clean_detail = detail.strip()[:240]
        if not clean_detail:
            return
        self.db.execute(
            "INSERT INTO workspace_activity_logs(scope_key, branch_id, role_id, route, event_type, detail, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (scope_key, branch_id, role_id, route[:80], event_type[:48], clean_detail, int(time.time())),
        )
        self.db.commit()

    def recent_activity_logs(
        self, limit: int = 40, scope_key: str | None = None, branch_id: int | None = None,
    ) -> list[dict[str, Any]]:
        rows = self.db.execute(
            "SELECT id, branch_id, role_id, route, event_type, detail, created_at FROM workspace_activity_logs "
            "WHERE (? IS NULL OR scope_key = ?) AND (? IS NULL OR branch_id = ?) ORDER BY id DESC LIMIT ?",
            (scope_key, scope_key, branch_id, branch_id, limit),
        ).fetchall()
        return [
            {
                "id": r["id"],
                "branchId": r["branch_id"],
                "roleId": r["role_id"],
                "route": r["route"],
                "eventType": r["event_type"],
                "detail": r["detail"],
                "createdAt": r["created_at"],
            }
            for r in rows
        ]

    # ---- Context memory: notes the user asked the agent to keep (per user, branch and role) ----------------------

    def add_memory(self, scope_key: str, text: str) -> dict[str, Any] | None:
        clean = redact_text(" ".join(text.split()))[:MAX_MEMORY_CHARS]
        if not clean:
            return None
        exists = self.db.execute(
            "SELECT id FROM workspace_user_memory WHERE scope_key = ? AND lower(text) = lower(?)", (scope_key, clean)
        ).fetchone()
        if exists is None:
            self.db.execute("INSERT INTO workspace_user_memory(scope_key, text, created_at) VALUES (?, ?, ?)",
                            (scope_key, clean, int(time.time())))
            # Keep only the newest notes.
            self.db.execute(
                "DELETE FROM workspace_user_memory WHERE scope_key = ? AND id NOT IN ("
                "SELECT id FROM workspace_user_memory WHERE scope_key = ? ORDER BY id DESC LIMIT ?)",
                (scope_key, scope_key, MAX_MEMORIES),
            )
            self.db.commit()
        return {"text": clean}

    def list_memory(self, scope_key: str) -> list[dict[str, Any]]:
        rows = self.db.execute(
            "SELECT id, text, created_at FROM workspace_user_memory WHERE scope_key = ? ORDER BY id DESC LIMIT ?",
            (scope_key, MAX_MEMORIES),
        ).fetchall()
        return [{"id": r["id"], "text": r["text"], "createdAt": r["created_at"]} for r in rows]

    def forget_memory(self, scope_key: str, match: str = "") -> int:
        """Delete notes containing `match` (case-insensitive), or every note when it is empty."""
        if match.strip():
            literal = match.strip().lower().replace("!", "!!").replace("%", "!%").replace("_", "!_")
            cursor = self.db.execute(
                "DELETE FROM workspace_user_memory WHERE scope_key = ? AND lower(text) LIKE ? ESCAPE '!'",
                (scope_key, f"%{literal}%"),
            )
        else:
            cursor = self.db.execute("DELETE FROM workspace_user_memory WHERE scope_key = ?", (scope_key,))
        self.db.commit()
        return cursor.rowcount

    def record_feedback(
        self,
        *,
        scope_key: str,
        branch_id: int,
        role_id: int,
        route: str,
        intent: str,
        question_summary: str,
        rating: str,
        note: str = "",
    ) -> dict[str, Any]:
        now = int(time.time())
        cur = self.db.execute(
            "INSERT INTO workspace_feedback(scope_key, branch_id, role_id, route, intent, question_summary, rating, note, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (scope_key, branch_id, role_id, route[:80], intent[:48], question_summary[:200], rating[:24], note.strip()[:400], now),
        )
        self.db.commit()
        return {"id": cur.lastrowid, "rating": rating, "route": route, "createdAt": now}

    def recent_feedback(self, limit: int = 30, branch_id: int | None = None) -> list[dict[str, Any]]:
        rows = self.db.execute(
            "SELECT id, branch_id, role_id, route, intent, question_summary, rating, note, created_at "
            "FROM workspace_feedback WHERE (? IS NULL OR branch_id = ?) ORDER BY id DESC LIMIT ?",
            (branch_id, branch_id, limit),
        ).fetchall()
        return [
            {
                "id": r["id"],
                "branchId": r["branch_id"],
                "roleId": r["role_id"],
                "route": r["route"],
                "intent": r["intent"],
                "questionSummary": r["question_summary"],
                "rating": r["rating"],
                "note": r["note"],
                "createdAt": r["created_at"],
            }
            for r in rows
        ]
