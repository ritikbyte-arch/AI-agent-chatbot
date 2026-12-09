"""Context memory: what the user asks the agent to remember, per user/branch/role, plus earlier topics (2026-12-08)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from his_ai.memory import MAX_MEMORIES, earlier_topics, parse_memory_command
from his_ai.workspace_store import WorkspaceStore
from tests.test_agent_loop import ADMIN, PHARMACIST, FakeChatModel, app_with, chat


def test_memory_commands_in_english_and_hinglish():
    assert parse_memory_command("Remember that I work in the main pharmacy store") == (
        "remember", "I work in the main pharmacy store")
    assert parse_memory_command("please note: reports should be in Hinglish") == (
        "remember", "reports should be in Hinglish")
    assert parse_memory_command("main OT coordinator hoon yaad rakhna") == ("remember", "main OT coordinator hoon")
    assert parse_memory_command("What do you remember about me?") == ("recall", "")
    assert parse_memory_command("forget everything") == ("forget", "")
    assert parse_memory_command("forget the pharmacy store note") == ("forget", "the pharmacy store note")
    for q in ("I forgot my password", "how do I remember my login?", "note the GRN number", "remember"):
        assert parse_memory_command(q) is None, q


def test_store_keeps_memories_per_scope_masks_contact_details_and_caps_the_list(tmp_path):
    store = WorkspaceStore(tmp_path / "m.sqlite3", "secret")
    store.add_memory("scope-a", "Call me on 9876543210 for approvals")
    assert store.list_memory("scope-a")[0]["text"] == "Call me on [phone] for approvals"
    assert store.list_memory("scope-b") == []  # never shared across users, branches or roles
    store.add_memory("scope-a", "Call me on 9876543210 for approvals")  # duplicates are not stored twice
    assert len(store.list_memory("scope-a")) == 1
    for i in range(MAX_MEMORIES + 5):
        store.add_memory("scope-a", f"note number {i}")
    kept = store.list_memory("scope-a")
    assert len(kept) == MAX_MEMORIES and kept[0]["text"] == f"note number {MAX_MEMORIES + 4}"  # newest first
    assert store.forget_memory("scope-a", "number 3") >= 1
    remaining = len(store.list_memory("scope-a"))
    assert store.forget_memory("scope-a", "") == remaining
    assert store.list_memory("scope-a") == []


def test_earlier_topics_cover_questions_that_fell_out_of_the_history_window():
    history = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"turn {i}"} for i in range(16)]
    assert earlier_topics(history, keep_last=6) == ["turn 0", "turn 2", "turn 4", "turn 6", "turn 8"]
    assert earlier_topics(history[:6], keep_last=6) == []


def test_chat_remembers_recalls_and_forgets_and_the_model_sees_memory_as_untrusted_context():
    model = FakeChatModel(["Here is the stock."], repeat_last=True)
    with TestClient(app_with(model)) as client:
        saved = chat(client, "Remember that I manage the main pharmacy store")
        assert saved["provider"] == "memory" and "I manage the main pharmacy store" in saved["answer"]
        other_user = chat(client, "What do you remember about me?", headers=ADMIN)
        assert "main pharmacy" not in other_user["answer"]
        recall = chat(client, "What do you remember about me?")
        assert "I manage the main pharmacy store" in recall["answer"]
        chat(client, "Which medicines are expiring soon?")
        context = model.calls[-1]["messages"][-1]["content"]
        system = model.calls[-1]["messages"][0]["content"]
        assert "I manage the main pharmacy store" in context and "main pharmacy" not in system
        listed = client.get("/internal/workspace/memory", params={"branchId": 1, "roleId": 5101},
                            headers=PHARMACIST).json()
        assert [m["text"] for m in listed["memories"]] == ["I manage the main pharmacy store"]
        forgot = chat(client, "forget everything")
        assert forgot["provider"] == "memory" and "1" in forgot["answer"]
        assert client.get("/internal/workspace/memory", params={"branchId": 1, "roleId": 5101},
                          headers=PHARMACIST).json()["memories"] == []
        assert client.get("/internal/workspace/memory", params={"branchId": 1, "roleId": 5101}).status_code == 401


def test_partition_keys_never_merge_users_whose_tokens_carry_no_user_claim():
    from his_ai.workspace_store import scope_partition_key

    assert scope_partition_key("Bearer opaque-a", 1, 2) != scope_partition_key("Bearer opaque-b", 1, 2)
    import base64
    import json

    def jwt(claims):
        body = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
        return f"Bearer h.{body}.s"
    # The same HIS user keeps one partition across sessions; a token without a user claim gets its own.
    assert scope_partition_key(jwt({"userId": 7, "hospId": 1, "jti": "x"}), 1, 2) == scope_partition_key(
        jwt({"userId": 7, "hospId": 1, "jti": "y"}), 1, 2)
    assert scope_partition_key(jwt({"hospId": 1, "jti": "x"}), 1, 2) != scope_partition_key(
        jwt({"hospId": 1, "jti": "y"}), 1, 2)


def test_forget_strips_the_same_lead_words_remember_does():
    """Live test 2026-12-08: "Forget that I work in billing" found nothing because "that" stayed in the search."""
    from his_ai.memory import parse_memory_command

    assert parse_memory_command("Forget that I work in the billing department") == (
        "forget", "I work in the billing department")
    assert parse_memory_command("please forget about the main store.") == ("forget", "the main store")
    assert parse_memory_command("bhool jao ki main billing mein hoon") == ("forget", "main billing mein hoon")
    assert parse_memory_command("forget everything") == ("forget", "")
