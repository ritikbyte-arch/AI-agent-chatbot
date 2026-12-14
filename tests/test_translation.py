import asyncio
import json

import httpx
import pytest

from his_ai.translation import (
    TranslationUnavailable,
    Translator,
    apply_glossary,
    has_devanagari,
    normalize_digits,
    protect,
    restore,
)


def fake_server(translate, calls=None):
    """A stand-in IndicTrans2 server: `translate(text, src, tgt)` per segment."""

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if calls is not None:
            calls.append(body)
        return httpx.Response(200, json={"text": [translate(t, body["src"], body["tgt"]) for t in body["text"]]})

    return httpx.MockTransport(handler)


def tag(text, src, tgt):
    return f"[{tgt}] {text}"


def test_loopback_only():
    with pytest.raises(ValueError, match="loopback"):
        Translator("http://10.0.0.5:18084")
    assert Translator("http://127.0.0.1:18084/").endpoint == "http://127.0.0.1:18084/translate"


def test_digits_devanagari_and_glossary():
    assert normalize_digits("वेंडर १२ का नंबर ९४१५") == "वेंडर 12 का नंबर 9415"
    assert has_devanagari("सभी वेंडर") and not has_devanagari("list vendors")
    assert apply_glossary("- Kashi Medicos (ID 1) - Active") == "- Kashi Medicos (ID 1) - सक्रिय"
    assert apply_glossary("Inactive, Active") == "निष्क्रिय, सक्रिय"


def test_protect_and_restore_values():
    text, values = protect("Vendor Guru Medico has GSTIN 09ABCDE1234F1Z5 and 30 credit days.", ["Guru Medico"])
    assert "Guru Medico" not in text and "09ABCDE1234F1Z5" not in text and "30" not in text
    assert values == ["Guru Medico", "GSTIN", "09ABCDE1234F1Z5", "30"]
    assert restore(text, values) == "Vendor Guru Medico has GSTIN 09ABCDE1234F1Z5 and 30 credit days."
    # Lost, duplicated or invented placeholders mean the sentence must not be used.
    assert restore(text.replace("[2]", ""), values) is None
    assert restore(text + " [1]", values) is None
    assert restore(text + " [9]", values) is None


def test_existing_brackets_survive_as_values():
    text, values = protect("See note [2] about OPD.")
    assert values == ["[2]", "OPD"]
    assert restore(text, values) == "See note [2] about OPD."


def test_to_hindi_keeps_data_lines_and_code():
    answer = ("Here are the vendors.\n\n- Kashi Medicos (ID 1) - Active - 9415012345\n- Guru Medico (ID 2) - Inactive\n"
              "| Name | Status |\n|---|---|\n```\nraw\n```\nOpen **Vendor Master** to edit.")
    calls = []
    out = asyncio.run(Translator("http://127.0.0.1:1", transport=fake_server(tag, calls)).to_hindi(
        answer, ["Vendor Master"]))
    lines = out.split("\n")
    assert lines[0] == "[hin_Deva] Here are the vendors."
    assert lines[2] == "- Kashi Medicos (ID 1) - सक्रिय - 9415012345"
    assert lines[3] == "- Guru Medico (ID 2) - निष्क्रिय"
    assert lines[4:9] == ["| Name | Status |", "|---|---|", "```", "raw", "```"]
    assert lines[9] == "[hin_Deva] Open Vendor Master to edit."
    sent = [t for c in calls for t in c["text"]]
    assert all("Kashi" not in t and "raw" not in t and "Vendor Master" not in t for t in sent)


def test_to_hindi_keeps_sentence_english_when_placeholder_lost():
    def drop_placeholders(text, src, tgt):
        return "अनुवाद"  # the model ate the placeholder

    out = asyncio.run(Translator("http://127.0.0.1:1", transport=fake_server(drop_placeholders)).to_hindi(
        "Vendor 12 is saved. Please check."))
    assert out == "Vendor 12 is saved. अनुवाद"


def test_to_english_keeps_latin_names_and_numbers():
    calls = []

    def echo(text, src, tgt):
        return f"show contact of {text.split()[0]}"

    out = asyncio.run(Translator("http://127.0.0.1:1", transport=fake_server(echo, calls)).to_english(
        "Kashi Medicos का संपर्क नंबर दिखाओ"))
    assert out == "show contact of Kashi Medicos"
    assert calls[0]["src"] == "hin_Deva" and calls[0]["tgt"] == "eng_Latn"
    assert "Kashi" not in calls[0]["text"][0]


def test_to_english_skips_latin_text_and_normalises_digits():
    calls = []
    t = Translator("http://127.0.0.1:1", transport=fake_server(tag, calls))
    assert asyncio.run(t.to_english("show vendor १२")) == "show vendor 12"
    assert calls == []


def test_to_english_falls_back_to_typed_sentence():
    out = asyncio.run(Translator("http://127.0.0.1:1", transport=fake_server(lambda *a: "vendor")).to_english(
        "दवा 12 दिखाओ"))
    assert out == "दवा 12 दिखाओ"


@pytest.mark.parametrize("response", [httpx.Response(500), httpx.Response(200, json={"text": ["a", "b"]}),
                                      httpx.Response(200, content=b"not json")])
def test_server_problems_raise_unavailable(response):
    transport = httpx.MockTransport(lambda request: response)
    with pytest.raises(TranslationUnavailable):
        asyncio.run(Translator("http://127.0.0.1:1", transport=transport).to_hindi("Hello there."))


def test_connect_error_raises_unavailable():
    def refuse(request):
        raise httpx.ConnectError("refused")

    with pytest.raises(TranslationUnavailable):
        asyncio.run(Translator("http://127.0.0.1:1", transport=httpx.MockTransport(refuse)).to_english("नमस्ते"))


def test_batches_long_answers():
    calls = []
    answer = " ".join(f"Sentence number {chr(65 + i)} here." for i in range(20))
    asyncio.run(Translator("http://127.0.0.1:1", transport=fake_server(tag, calls)).to_hindi(answer))
    assert [len(c["text"]) for c in calls] == [16, 4]


def test_hindi_his_terms_become_english_before_translation():
    """Regression 2026-12-10: IndicTrans2 turned विक्रेता into "seller", so the vendor screen was not found."""
    calls = []
    t = Translator("http://127.0.0.1:1", transport=fake_server(lambda text, *a: text, calls))
    asyncio.run(t.to_english("नए विक्रेता का जीएसटीआईएन कहाँ डालें?"))
    sent = calls[0]["text"][0]
    assert "विक्रेता" not in sent and "जीएसटीआईएन" not in sent and "[1]" in sent and "[2]" in sent
    _text, values = protect("1500 पर 12% GST")
    assert values == ["1500", "12%", "GST"]


def test_hindi_golden_cases_all_have_english_twins_and_score_offline():
    from his_ai.knowledge.golden import DEFAULT_CASES, load_cases
    from his_ai.knowledge.hindi_golden import (
        HINDI_CASES,
        load_hindi_cases,
        preserved_values,
        run,
    )

    twins = {c.id: c for c in load_cases(DEFAULT_CASES)}
    cases = load_hindi_cases(HINDI_CASES, twins)
    assert len(cases) >= 40 and {c["twin"] for c in cases} == {c for c in twins if c.startswith("en-")}

    async def perfect(question):  # a translator that returns the English twin exactly
        return next(twins[c["twin"]].question for c in cases if c["question"] == question)

    report = run(cases[:6], twins, perfect)
    assert report["metrics"]["hi"] and report["suite"] == "golden-agent-decisions-hindi"
    assert preserved_values("१५०० पर 12% GST", "12% GST on 1500") == []
    assert preserved_values("मोबाइल 9876543210", "mobile 987") == ["9876543210"]


def test_ui_labels_stay_english_and_safety_sentences_have_fixed_hindi():
    """Live test 2026-12-10: "press Save for you" came back as nonsense and "Nothing has been saved." as "nothing is
    left"."""
    calls = []
    answer = "**Nothing has been saved.** I can't press Save for you: check the form and click **Save** yourself."
    out = asyncio.run(Translator("http://127.0.0.1:1", transport=fake_server(tag, calls)).to_hindi(answer))
    assert out.startswith("अभी कुछ भी सेव नहीं हुआ है। [hin_Deva] I can't press Save for you")
    sent = calls[0]["text"]
    assert len(sent) == 1 and "Save" not in sent[0] and "Nothing" not in sent[0]
    _, values = protect("Next step: Verify the change, then open Vendor Master.", labels=True)
    assert values == ["Vendor Master"]


@pytest.mark.parametrize(("translated", "expected"), [
    # Voice test 2026-12-12: the assistant is female (owner 2026-12-11), the translator writes masculine.
    ("मैं इस अनुरोध पर काम नहीं कर सका।", "मैं इस अनुरोध पर काम नहीं कर सकी।"),
    ("मैं वेंडर मास्टर खोल रहा हूँ।", "मैं वेंडर मास्टर खोल रही हूँ।"),
    ("मैं आपकी मदद कर सकता हूं।", "मैं आपकी मदद कर सकती हूं।"),
    ("मैं इसे भर दूँगा।", "मैं इसे भर दूँगी।"),
    ("मैं बता चुका हूँ।", "मैं बता चुकी हूँ।"),
    ("मैं विक्रेता संपर्क नंबरों को अपडेट नहीं कर सकता।", "मैं विक्रेता संपर्क नंबरों को अपडेट नहीं कर सकती।"),
    # Not about the assistant: unchanged.
    ("वेंडर सक्रिय किया गया।", "वेंडर सक्रिय किया गया।"),
    ("वह नहीं कर सका।", "वह नहीं कर सका।"),
    ("क्या आप सेव कर सकते हैं?", "क्या आप सेव कर सकते हैं?"),
])
def test_the_assistant_speaks_of_herself_in_the_feminine(translated: str, expected: str):
    from his_ai.translation import feminine_first_person
    assert feminine_first_person(translated) == expected


def _never(text, src, tgt):
    raise AssertionError(f"the translator was asked for {text!r}")


@pytest.mark.parametrize(("hindi", "english"), [
    # Voice test 2026-12-12: the translator made this "Give the contact number of the RRB 8808805047".
    ("वेंडर आर आर बी का कांटेक्ट नंबर 8808805047 करो", "change contact number of vendor RRB to 8808805047"),
    ("rrb का पिन कोड 221010 कर दो", "change pincode of vendor rrb to 221010"),
    ("वेंडर आर आर बी की क्रेडिट डेज़ 45 करो", "change credit days of vendor RRB to 45"),
    ("Kashi Medicos का मोबाइल नंबर बदलकर ९३०५३५३३५३ कर दो", "change contact number of vendor Kashi Medicos to 9305353353"),
    ("आर आर बी का ईमेल a@b.com कर दीजिए", "change email of vendor RRB to a@b.com"),
    ("एस आर पी ग्रुप का जीएसटीआईएन 09ABCDE1234F1Z5 करें", "change GSTIN of vendor SRP ग्रुप to 09ABCDE1234F1Z5"),
])
def test_a_spoken_hindi_vendor_edit_is_rewritten_in_code(hindi, english):
    translator = Translator("http://127.0.0.1:1", transport=fake_server(_never))
    if "ग्रुप" in english:  # a Hindi word in the name still goes to the translator, alone
        translator = Translator("http://127.0.0.1:1", transport=fake_server(lambda t, s, g: "Group"))
        english = english.replace("ग्रुप", "Group")
    assert asyncio.run(translator.to_english(hindi)) == english


def test_a_hindi_vendor_name_is_translated_on_its_own():
    calls = []
    translator = Translator("http://127.0.0.1:1", transport=fake_server(lambda t, s, g: "Kashi Medicos", calls))
    out = asyncio.run(translator.to_english("काशी मेडिकोस का पता लंका वाराणसी करो"))
    assert out == "change address of vendor Kashi Medicos to Kashi Medicos"  # fake server: one answer for all
    assert [c["text"] for c in calls] == [["काशी मेडिकोस", "लंका वाराणसी"]]  # one round trip


def test_a_hindi_question_that_is_not_an_edit_still_goes_to_the_translator():
    translator = Translator("http://127.0.0.1:1", transport=fake_server(lambda t, s, g: "show RRB contact number"))
    assert asyncio.run(translator.to_english("आर आर बी का कांटेक्ट नंबर दिखाओ")) == "show RRB contact number"
