"""Verify selected HIS read permissions using operator-confirmed synthetic fixtures."""

import argparse
import http.client
import json
import os
import re
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import urlencode


OPERATIONS = {
    "receiving-details": ("/api/Store/getStockReceivingDetails", {"receivingId"}),
    "chat-capabilities": ("/api/Chat/getChatCapabilities", {"branchId", "roleId"}),
}
CASE_ID = re.compile(r"[a-z][a-z0-9-]{0,63}\Z")
TOKEN_ENV = re.compile(r"HIS_SANDBOX_TOKEN_[A-Z0-9_]+\Z")
SAFE_BEARER = re.compile(r"[A-Za-z0-9._~-]+\Z")
MAX_BODY_BYTES = 1024 * 1024


@dataclass(frozen=True)
class Case:
    id: str
    operation: str
    path: str
    query: dict[str, int]
    token_env: str
    token: str = field(repr=False)
    expected: str

    @property
    def target(self):
        return self.path + "?" + urlencode(sorted(self.query.items()))


def load_cases(config, environment):
    if not isinstance(config, dict) or config.get("environment") != "synthetic-local":
        raise ValueError("Confirm the local sandbox and synthetic fixtures before running.")
    raw_cases = config.get("cases")
    if not isinstance(raw_cases, list) or not raw_cases:
        raise ValueError("Add synthetic allow and deny cases to the manifest.")
    cases = [parse_case(raw, environment) for raw in raw_cases]
    if len({case.id for case in cases}) != len(cases):
        raise ValueError("Use unique evidence labels for the cases.")
    allow = [case for case in cases if case.expected == "allow"]
    deny = [case for case in cases if case.expected == "deny"]
    if not deny or any(not has_controls(case, allow) for case in deny):
        raise ValueError("Each deny case needs a successful-control candidate for the same actor and a distinct authorized actor for the same request.")
    return cases


def parse_case(raw, environment):
    keys = {"id", "operation", "token_env", "query", "expected"}
    if not isinstance(raw, dict) or set(raw) != keys:
        raise ValueError("Unexpected fixture fields. Use local environment variables for tokens.")
    case_id, operation, token_env = raw["id"], raw["operation"], raw["token_env"]
    if not isinstance(case_id, str) or not CASE_ID.fullmatch(case_id):
        raise ValueError("Use opaque lowercase case labels.")
    if not isinstance(operation, str) or operation not in OPERATIONS:
        raise ValueError("Operation is outside the synthetic read allowlist.")
    if not isinstance(token_env, str) or not TOKEN_ENV.fullmatch(token_env):
        raise ValueError("Use a HIS_SANDBOX_TOKEN_* variable for each synthetic actor.")
    token = environment.get(token_env, "")
    if not SAFE_BEARER.fullmatch(token):
        raise ValueError("A synthetic bearer token is missing or malformed.")
    path, query_keys = OPERATIONS[operation]
    query, expected = raw["query"], raw["expected"]
    if not isinstance(query, dict) or set(query) != query_keys or any(
        type(value) is not int or not 0 < value <= 2_147_483_647 for value in query.values()
    ):
        raise ValueError("Use only the required positive integer fixture identifiers.")
    if expected not in ("allow", "deny"):
        raise ValueError("Set the expected outcome to allow or deny.")
    return Case(case_id, operation, path, query, token_env, token, expected)


def has_controls(case, controls):
    return any(control.token_env == case.token_env for control in controls) and any(
        control.target == case.target and control.token != case.token for control in controls
    )


def loopback_read(port, path, token):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.request("GET", path, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
        with connection.getresponse() as response:
            body = response.read(MAX_BODY_BYTES + 1)
            if len(body) > MAX_BODY_BYTES:
                raise ValueError("Response exceeded the evidence size limit.")
            return response.status, json.loads(body) if body else None
    finally:
        connection.close()


def matches(case, status, payload):
    envelope = payload if isinstance(payload, dict) else {}
    result, data = envelope.get("result"), envelope.get("data")
    if status in (403, 404):
        return case.expected == "deny" and (payload is None or (result is False and data is None))
    if status != 200 or result is not True or not isinstance(data, dict):
        return False
    if case.operation == "chat-capabilities":
        return set(data) == {"canUseChat"} and data["canUseChat"] is (case.expected == "allow")
    received_id = data.get("receivingId")
    return case.expected == "allow" and type(received_id) is int and received_id == case.query["receivingId"]


def run_checks(cases, read):
    evidence = {}
    passing_controls = []
    for case in sorted(cases, key=lambda item: item.expected):
        row = {"id": case.id, "operation": case.operation, "expected": case.expected,
               "status": None, "passed": False, "reason": "positive-control-failed"}
        evidence[case.id] = row
        if case.expected == "deny" and not has_controls(case, passing_controls):
            continue
        try:
            status, payload = read(case.target, case.token)
        except (OSError, ValueError, http.client.HTTPException):
            row["reason"] = "request-or-response-error"
            continue
        passed = matches(case, status, payload)
        row.update(status=status, passed=passed, reason="matched" if passed else "unexpected-outcome")
        if case.operation == "receiving-details":
            row["returned_requested_record"] = matches(replace(case, expected="allow"), status, payload)
        if passed and case.expected == "allow":
            passing_controls.append(case)
    return [evidence[case.id] for case in cases]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixtures", type=Path)
    parser.add_argument("--port", type=int, required=True)
    options = parser.parse_args()
    if not 1 <= options.port <= 65535:
        parser.error("port must be between 1 and 65535")
    try:
        cases = load_cases(json.loads(options.fixtures.read_text(encoding="utf-8-sig")), os.environ)
    except (OSError, ValueError):
        print("Invalid synthetic fixture manifest or missing sandbox token. No requests sent.", file=sys.stderr)
        return 2
    results = run_checks(cases, lambda path, token: loopback_read(options.port, path, token))
    passed = all(row["passed"] for row in results)
    print(json.dumps({"scope": "operator-confirmed local synthetic read fixtures", "passed": passed, "cases": results}, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
