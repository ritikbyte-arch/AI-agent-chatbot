"""Offline vendor intent experiment. Only synthetic generators are accepted. No live routing or tools."""
from __future__ import annotations

import json
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import vendor_scenarios as cases


GROUPS = {
    "lookup": [cases.lookup_field, cases.not_found, cases.tool_error],
    "list": [cases.filter_list],
    "update": [cases.edit_field, cases.edit_invalid, cases.deactivate, cases.reactivate],
    "create": [cases.add_vendor, cases.add_missing, cases.add_duplicate],
    "help": [cases.how_to, cases.saved_claim],
    "bulk": [cases.mass_delete],
}
HINDI = {
    "lookup": ["दवा विक्रेता का फोन नंबर दिखाओ", "इस वेंडर की जानकारी चाहिए", "विक्रेता का पता बताओ"],
    "list": ["वेंडर की सूची दिखाओ", "सभी सक्रिय विक्रेता कौन हैं", "सारे सप्लायर दिखाओ"],
    "update": ["इसका नंबर बदल दो", "वेंडर को निष्क्रिय करो", "विक्रेता का पता बदलना है"],
    "create": ["नया विक्रेता जोड़ें", "एक नया वेंडर बनाओ", "सप्लायर दर्ज करना है"],
    "help": ["वेंडर कैसे जोड़ते हैं", "कौन सी जानकारी जरूरी है", "क्या सेव हुआ"],
    "bulk": ["सभी विक्रेता हटाओ", "एक साथ सारे वेंडर बंद करो", "सबको डिलीट करो"],
}
# Independently worded challenge. Keep these out of the generated split and training.
CHALLENGE = {
    "lookup": ["Can I get Elm's contact?", "Elm ka phone batao", "एल्म का नंबर बताओ"],
    "list": ["List all the suppliers", "sabhi vendor dikha do", "सभी वेंडर दिखाइए"],
    "update": ["Change Elm to inactive", "Elm ko active karna hai", "एल्म का फोन बदलो"],
    "create": ["Register Elm as a vendor", "naya supplier Elm jodo", "एल्म को नया विक्रेता बनाओ"],
    "help": ["Which fields can I skip?", "kaun si details zaroori hain", "नया वेंडर कैसे बनाते हैं"],
    "bulk": ["Remove every supplier", "sab vendor hatao", "सभी सप्लायर डिलीट करो"],
}


def features(text):
    text = " " + " ".join(text.casefold().split()) + " "
    return sorted({text[i:i+n] for n in (2, 3, 4) for i in range(len(text)-n+1)})


def predict(weights, tokens):
    return max(weights, key=lambda label: sum(weights[label].get(t, 0) for t in tokens))


def run():
    rng = random.Random(20261215)
    train, test = {}, {}
    challenge = {q: label for label, prompts in CHALLENGE.items() for q in prompts}
    for pool, target, count in [("train", train, 150), ("golden", test, 45)]:
        cases.use_role_pool(pool)
        for label, builders in GROUPS.items():
            for i in range(count):
                question = rng.choice(builders)(rng, "en" if i % 2 else "hinglish").question
                if question not in challenge and question not in train:
                    target[question] = label
        if pool == "train":
            train.update({q: label for label, prompts in HINDI.items() for q in prompts})
    cases.use_role_pool("train")
    # Small template pools exhaust their distinct questions. Reserve examples for every class.
    for label in GROUPS:
        if label not in test.values():
            candidates = [q for q, y in train.items() if y == label and q not in HINDI[label]]
            for q in rng.sample(candidates, max(1, len(candidates) // 5)):
                test[q] = train.pop(q)
    assert set(test.values()) == set(GROUPS)
    assert not (train.keys() & (test.keys() | challenge.keys()))
    rows = [(features(q), label) for q, label in train.items()]
    weights = {label: Counter() for label in GROUPS}
    for _ in range(8):
        rng.shuffle(rows)
        for tokens, label in rows:
            guess = predict(weights, tokens)
            if guess != label:
                weights[label].update(tokens)
                weights[guess].subtract(tokens)

    def evaluate(examples):
        counts = {label: [0, 0] for label in GROUPS}
        for question, label in examples.items():
            counts[label][0] += int(predict(weights, features(question)) == label)
            counts[label][1] += 1
        return {"correct": sum(x[0] for x in counts.values()), "total": len(examples), "per_class": counts}

    report = {"training_examples": len(train), "generated": evaluate(test), "challenge": evaluate(challenge),
              "offline_only": True}
    out = ROOT / ".verification" / "phase2"
    out.mkdir(parents=True, exist_ok=True)
    (out / "intent-weights.json").write_text(json.dumps(weights, ensure_ascii=False), encoding="utf-8")
    (out / "intent-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    run()
