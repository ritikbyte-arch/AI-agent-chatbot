"""Hindi chat (owner decision 2026-12-10): translated at the API edge, the agent stays English."""

import json

import httpx
from fastapi.testclient import TestClient
from test_enterprise_agent import build_his_mock
from test_speech import PARAMS, wav, whisper_server

from his_ai.native_workspace import create_app
from his_ai.speech import SpeechToText
from his_ai.translation import UNAVAILABLE_NOTE, Translator

CHAT = "/internal/workspace/chat"
AUTH = {"Authorization": "Bearer valid-pharmacist"}
ADMIN = {"Authorization": "Bearer valid-admin"}
HINDI_EXPIRY = "फार्मेसी में कौन सी दवाइयाँ 30 दिन में एक्सपायर होंगी?"


def translation_server(calls: list[dict]) -> httpx.MockTransport:
    """hi->en knows one question; en->hi tags each sentence and keeps its placeholders, like IndicTrans2."""

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append(body)
        if body["src"] == "hin_Deva":
            out = ["Which medicines in pharmacy will expire in [1] days?" if "फार्मेसी" in t else "hello"
                   for t in body["text"]]
        else:
            out = [f"हिन्दी: {t}" for t in body["text"]]
        return httpx.Response(200, json={"text": out})

    return httpx.MockTransport(handler)


def app_with(calls: list[dict] | None = None, **kwargs):
    translator = Translator("http://127.0.0.1:18084", transport=translation_server(calls)) if calls is not None else None
    return create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=build_his_mock(), translator=translator,
                      **kwargs)


def test_hindi_question_runs_the_english_agent_and_answers_in_hindi():
    calls: list[dict] = []
    with TestClient(app_with(calls)) as client:
        data = client.post(CHAT, headers=AUTH, json={**PARAMS, "language": "hi", "query": HINDI_EXPIRY}).json()
        assert "get_pharmacy_stock_and_expiry" in data["toolsUsed"]
        assert "हिन्दी:" in data["answer"]
        assert "Paracetamol" in data["answer"]  # HIS values are never translated
        assert calls[0]["src"] == "hin_Deva" and "30" not in calls[0]["text"][0]
        assert all("Paracetamol" not in t for c in calls[1:] for t in c["text"])

        # History: English for the agent, Hindi for display when the conversation is reopened.
        convo = client.get(f"/internal/workspace/conversations/{data['conversationId']}", headers=AUTH,
                           params=PARAMS).json()["messages"]
        assert convo[0]["content"] == HINDI_EXPIRY
        assert convo[1]["content"] == data["answer"]
        assert convo[0]["metadata"]["display"]["language"] == "hi"


def test_hindi_without_translation_server_answers_in_english_with_a_note():
    with TestClient(app_with(None)) as client:
        data = client.post(CHAT, headers=AUTH, json={**PARAMS, "language": "hi", "query": "Pharmacy mein kaun medicines "
                                                     "30 days mein expire hone wali hain?"}).json()
        assert data["answer"].startswith(UNAVAILABLE_NOTE)
        assert "Paracetamol" in data["answer"]


def test_form_values_are_not_translated():
    """While a form waits for a value, the reply goes to the agent as typed (digits normalised only)."""
    calls: list[dict] = []
    with TestClient(app_with(calls)) as client:
        def say(query: str, cid: str | None = None) -> dict:
            body = {**PARAMS, "language": "hi", "query": query} | ({"conversationId": cid} if cid else {})
            return client.post(CHAT, headers=ADMIN, json=body).json()

        r1 = say("add new user name is Ram in front office in HIS")
        cid = r1["conversationId"]
        say("Male", cid)
        before = len([c for c in calls if c["src"] == "hin_Deva"])
        r3 = say("१९९५-०५-१०", cid)
        assert len([c for c in calls if c["src"] == "hin_Deva"]) == before  # not sent for translation
        assert any(a.get("fields", {}).get("dob") == "1995-05-10" or "1995-05-10" in json.dumps(a)
                   for a in r3["uiActions"])


def test_hindi_stream_sends_no_english_draft():
    calls: list[dict] = []
    with TestClient(app_with(calls)) as client:
        text = client.post(CHAT, headers=AUTH, json={**PARAMS, "language": "hi", "stream": True,
                                                     "query": HINDI_EXPIRY}).text
        events = [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]
        assert not any(e.get("type") == "delta" for e in events)
        assert "हिन्दी:" in events[-1]["payload"]["answer"]


def test_proactive_accepts_hindi_chats():
    with TestClient(app_with([])) as client:
        resp = client.get("/internal/workspace/proactive", headers=AUTH, params={**PARAMS, "language": "hi"})
        assert resp.status_code == 200


def test_hindi_speech_goes_to_the_hindi_model():
    seen: list[httpx.Request] = []
    hindi = SpeechToText("http://127.0.0.1:18083", transport=whisper_server(" सभी वेंडर दिखाओ", seen), language="hi")
    english = SpeechToText("http://127.0.0.1:18082", transport=whisper_server())
    headers = {**ADMIN, "Origin": "http://localhost:5173", "Content-Type": "audio/wav"}
    with TestClient(app_with([], speech=english, speech_hi=hindi)) as client:
        status = client.get("/internal/workspace/speech", headers=ADMIN).json()
        assert status == {"available": True, "hindi": True, "translation": True}
        resp = client.post("/internal/workspace/transcribe", headers=headers, params={**PARAMS, "language": "hi"},
                           content=wav(1.0))
        assert resp.json() == {"text": "सभी वेंडर दिखाओ"}
        form = seen[0].content.decode("utf-8", "replace")
        assert 'name="language"\r\n\r\nhi' in form and "जीएसटीआईएन" in form
    with TestClient(app_with([], speech=english)) as client:
        resp = client.post("/internal/workspace/transcribe", headers=headers, params={**PARAMS, "language": "hi"},
                           content=wav(1.0))
        assert resp.status_code == 503 and resp.json()["code"] == "SPEECH_UNAVAILABLE"
