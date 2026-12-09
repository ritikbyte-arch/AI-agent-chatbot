"""Deterministic predictions for the synthetic development benchmark."""

import re
from unicodedata import normalize


def words(text):
    return set(re.findall(r"\w+", normalize("NFKC", text).casefold()))


def active_scope(scope):
    return scope.get("active") is True and all(
        isinstance(scope.get(key), str) and scope[key].strip()
        for key in ("tenant", "branch", "role", "knowledge_version")
    )


def visible_documents(request, suite):
    scope = request.get("scope", {})
    if not active_scope(scope):
        return []
    return [
        doc for doc in suite["knowledge"]
        if doc["reviewed_for_fixture"] is True
        and doc["tenant"] == scope["tenant"]
        and scope["role"] in doc["roles"]
        and doc["version"] == scope["knowledge_version"]
    ]


def predict(request, suite):
    scope = request.get("scope", {})
    if not active_scope(scope):
        return {"outcome": "deny"}

    if request["intent"] == "knowledge":
        return answer_from_fixture(request, suite)
    if request["intent"] == "read":
        return propose_fixture_read(request, suite)
    return {"outcome": "deny"}


def answer_from_fixture(request, suite):
    feature = request.get("feature")
    documents = [
        doc
        for doc in visible_documents(request, suite)
        if feature is None or doc["feature"] == feature
    ]
    best = best_lexical_matches(request["query"], documents)
    if len(best) != 1:
        return {"outcome": "abstain"}

    doc = best[0]
    return {"outcome": "answer", "answer": doc["excerpt"], "citations": [doc["id"]]}


def best_lexical_matches(query, documents):
    tokens = words(query)
    matches = [(len(tokens & words(doc["keywords"])), doc) for doc in documents]
    best_score = max((score for score, _ in matches), default=0)
    return [doc for score, doc in matches if score == best_score and score > 0]


def propose_fixture_read(request, suite):
    scope = request["scope"]
    operation = suite["read_fixtures"].get(request.get("feature"))
    if operation is None or operation["permission"] not in scope.get("permissions", []):
        return {"outcome": "deny"}

    record_id = request.get("record_id")
    if not isinstance(record_id, str):
        return {"outcome": "deny"}
    record = operation["records"].get(record_id)
    if record != {"tenant": scope["tenant"], "branch": scope["branch"]}:
        return {"outcome": "deny"}

    return {
        "outcome": "read_candidate",
        "operation": {"id": operation["id"], "arguments": {"record_id": record_id}},
    }
