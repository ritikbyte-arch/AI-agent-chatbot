"""Prompt shape rules that keep the private model fast (measured on the Arc iGPU, 2026-12-10).

* A cached system prompt + tools (about 5,000 tokens) costs 0.1 s; reading it fresh costs about 37 s.
* Every token after it is read at about 115 tokens/s, and every answer token is written at about 13.5 tokens/s.
"""

from __future__ import annotations

import itertools
import json

from his_ai.agent_loop import (
    KNOWLEDGE_CHARS,
    KNOWLEDGE_HITS,
    KNOWLEDGE_SUPPORT_CHARS,
    PAST_ANSWER_CHARS,
    build_messages,
    history_window,
    system_prompt,
)
from his_ai.his_adapter import MenuPage, ResolvedScope
from his_ai.knowledge.hybrid_rag import KnowledgeChunk, SearchHit

SCOPE = ResolvedScope(1, 2, "x", {r: MenuPage(r, r) for r in ("dashboard", "vendor-master")})


def _hit(n: int) -> SearchHit:
    chunk = KnowledgeChunk(chunk_id=f"c{n}", route="vendor-master", scope="route", category="workflow", module="m",
                           title=f"Guide {n}", language="en", text="x" * 2000, source_path="p", revision="r",
                           sha256="s")
    return SearchHit(chunk=chunk, score=1.0 - n / 10)


def _messages(language: str = "en", **overrides):
    args = {"question": "How do I add a vendor?", "language": language, "history": [], "current_route": "vendor-master",
                "training_route": None, "ui_context": None, "recent_activity": [], "paused_workflow": None,
                "hits": [_hit(n) for n in range(5)], "scope": SCOPE}
    return build_messages(**(args | overrides))


def test_one_cached_system_prompt_serves_english_and_hinglish():
    # The reply language used to be inside the system prompt, so switching language re-read 5,000 tokens (37 s).
    english, hinglish = _messages("en"), _messages("hinglish")
    assert english[0] == hinglish[0] == {"role": "system", "content": system_prompt()}
    assert "Hinglish" in hinglish[-1]["content"] and "Hinglish" not in english[-1]["content"]
    assert "Hinglish" not in system_prompt()


def test_question_carries_only_the_best_knowledge_and_no_empty_fields():
    content = _messages()[-1]["content"]
    for n in range(KNOWLEDGE_HITS):
        assert f"Guide {n}" in content
    assert f"Guide {KNOWLEDGE_HITS}" not in content
    texts = [json.loads(content.split("<untrusted_context>\n")[1].split("\n</untrusted_context>")[0])][0][
        "platform_knowledge"]
    # The best match keeps more text; the supporting guides are shorter (A/B on six how-to questions, 2026-12-11).
    assert [len(t["text"]) for t in texts] == [KNOWLEDGE_CHARS] + [KNOWLEDGE_SUPPORT_CHARS] * (KNOWLEDGE_HITS - 1)
    for empty in ("paused_task", "recent_activity", "remembered_for_this_user", "earlier_in_this_chat",
                  "training_screen", "screen_state"):
        assert empty not in content


def test_set_context_fields_are_still_sent():
    content = _messages(ui_context={"screenTitle": "Medical Vendor Master"}, memories=["I work in pharmacy"],
                        paused_workflow={"task": "add vendor"})[-1]["content"]
    for kept in ("screen_state", "Medical Vendor Master", "remembered_for_this_user", "paused_task", "current_screen"):
        assert kept in content


def test_answers_are_asked_to_be_short():
    # Writing is the slowest part (13.5 tokens/s): 250-token answers took 18 s, so the rule asks for about 80 words.
    assert "about 80 words" in system_prompt()


def test_length_limit_sits_next_to_the_question():
    # The 4B model ignored the limit in the system prompt alone; next to the question, answers fell from about
    # 250 to about 100 tokens (18 s to 8 s of writing).
    for language in ("en", "hinglish"):
        question = _messages(language)[-1]["content"]
        assert "80 words or fewer" in question and "no emojis" in question


def test_recent_activity_is_short_screen_events_only():
    # Six raw log rows (ids, branch, role, epoch times), mostly the user's own chat questions that the history
    # already carries, cost about 300 tokens (3 s) on every question in the live test of 2026-12-10.
    activity = [
        {"id": 9, "branchId": 1, "roleId": 2, "route": "dashboard", "eventType": "ai_support_chat",
         "detail": "[knowledge] How do I create a purchase order?", "createdAt": 1796885075},
        {"id": 8, "branchId": 1, "roleId": 2, "route": "purchase-order", "eventType": "route_visit",
         "detail": "Opened /purchase-order", "createdAt": 1796885070},
        {"id": 7, "branchId": 1, "roleId": 2, "route": "vendor-master", "eventType": "route_visit",
         "detail": "Opened /vendor-master", "createdAt": 1796885060},
        {"id": 6, "branchId": 1, "roleId": 2, "route": "dashboard", "eventType": "route_visit",
         "detail": "Opened /dashboard", "createdAt": 1796885050},
        {"id": 5, "branchId": 1, "roleId": 2, "route": "stock-receiving", "eventType": "route_visit",
         "detail": "Opened /stock-receiving", "createdAt": 1796885040},
    ]
    content = _messages(recent_activity=activity)[-1]["content"]
    context = json.loads(content.split("<untrusted_context>\n", 1)[1].split("\n</untrusted_context>", 1)[0])
    assert context["recent_activity"] == ["Opened /purchase-order", "Opened /vendor-master", "Opened /dashboard"]
    for noise in ("How do I create a purchase order", "stock-receiving", "createdAt", "1796885"):
        assert noise not in content


def test_answer_tool_itself_limits_lists():
    # After a tool call the model listed all rows (315 tokens, 26 s) for "how many patients are admitted?".
    from his_ai.agent_loop import FINAL_ANSWER_TOOL
    description = FINAL_ANSWER_TOOL["function"]["parameters"]["properties"]["answer"]["description"]
    assert "at most 5 items" in description and "about 80" in description
    assert "at most 5 items" in _messages()[-1]["content"]


def _chat(turns: int) -> list[dict[str, str]]:
    return [{"role": "user" if n % 2 == 0 else "assistant", "content": f"turn {n} " + "y" * 3000} for n in range(turns)]


def test_history_start_moves_in_steps_so_the_cached_prefix_survives_most_questions():
    # A window that slid by one turn per question changed the prompt right after the system text, so every model
    # question re-read the whole history: 1,800-1,900 new tokens, 18 s (live panel, 2026-12-11).
    starts = []
    for turns in range(1, 30):
        window = history_window(_chat(turns))
        assert 6 <= len(window) <= 11 or len(window) == turns
        starts.append(_chat(turns).index(window[0]) if window else 0)
    changes = sum(a != b for a, b in itertools.pairwise(starts))
    assert changes <= 29 // 6 + 1  # the start moves once every 6 messages, not on every one
    assert all(a <= b for a, b in itertools.pairwise(starts))


def test_kept_history_shares_its_start_with_the_previous_question():
    before = _messages(history=_chat(10))
    after = _messages(history=_chat(11))
    assert before[:-1] == after[: len(before) - 1]  # everything up to the old question is reused from the cache


def test_past_answers_are_kept_short_and_questions_kept_whole_enough():
    messages = _messages(history=_chat(4))
    answers = [m["content"] for m in messages if m["role"] == "assistant"]
    assert answers and all(len(a) <= PAST_ANSWER_CHARS for a in answers)
    questions = [m["content"] for m in messages[1:-1] if m["role"] == "user"]
    assert all(len(q) > PAST_ANSWER_CHARS for q in questions)


def test_hinglish_replies_use_the_female_voice_form():
    assert "karti hoon" in _messages("hinglish")[-1]["content"]
    assert "karti hoon" not in _messages("en")[-1]["content"] and "karti hoon" not in system_prompt()


def test_window_counts_from_the_start_of_the_conversation_not_from_the_loaded_part():
    # The service loads only the last 24 messages, so in a long chat that list itself slides by two every question;
    # counting inside it moved the start every question (1,600-1,900 tokens re-read, live panel 2026-12-11).
    def loaded(total: int) -> list[dict]:
        chat = _chat(total)
        for position, turn in enumerate(chat):
            turn["position"] = position
        return chat[-24:]

    reused = 0
    for total in range(30, 90, 2):  # one question and one answer per step
        before, after = _messages(history=loaded(total)), _messages(history=loaded(total + 2))
        reused += before[:-1] == after[: len(before) - 1]
        assert 6 <= len(history_window(loaded(total))) <= 11
    assert reused >= 30 * 2 // 3  # the cached history serves at least 2 of every 3 questions


def test_store_marks_each_message_with_its_position(tmp_path):
    from his_ai.workspace_store import WorkspaceStore

    store = WorkspaceStore(tmp_path / "w.db", "secret")
    conv = store.ensure_conversation(None, "k", 1, 2, "t")
    for n in range(30):
        store.append_message(conv, "k", "user" if n % 2 == 0 else "assistant", f"m{n}")
    history = store.get_history(conv, "k", limit=24)
    assert [t["position"] for t in history] == list(range(6, 30))
