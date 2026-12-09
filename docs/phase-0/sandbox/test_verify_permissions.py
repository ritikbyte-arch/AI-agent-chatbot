import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from verify_permissions import load_cases, run_checks


OPERATOR = "HIS_SANDBOX_TOKEN_OPERATOR"
RESTRICTED = "HIS_SANDBOX_TOKEN_RESTRICTED"
TOKENS = {OPERATOR: "synthetic-operator-token", RESTRICTED: "synthetic-restricted-token"}


def receipt(case_id, actor, record, expected):
    return {"id": case_id, "operation": "receiving-details", "token_env": actor,
            "query": {"receivingId": record}, "expected": expected}


def manifest():
    return {"environment": "synthetic-local", "cases": [
        receipt("operator-control", OPERATOR, 101, "allow"),
        receipt("restricted-control", RESTRICTED, 102, "allow"),
        receipt("restricted-record", RESTRICTED, 101, "deny"),
    ]}


def success(status, path, token):
    return 200, {"result": True, "data": {"receivingId": int(path.rsplit("=", 1)[-1])}}


class PermissionVerifierTests(unittest.TestCase):
    def test_rejects_missing_sandbox_confirmation_before_network_use(self):
        config = manifest() | {"environment": "unconfirmed"}
        with self.assertRaises(ValueError):
            load_cases(config, TOKENS)

    def test_rejects_non_allowlisted_and_patient_routes(self):
        config = manifest()
        config["cases"][0]["operation"] = "/api/Patient/getPatientMaster"
        with self.assertRaises(ValueError):
            load_cases(config, TOKENS)

    def test_rejects_extra_query_fields_and_missing_tokens(self):
        config = manifest()
        config["cases"][0]["query"]["returnPrivateData"] = 1
        with self.assertRaises(ValueError):
            load_cases(config, TOKENS)
        with self.assertRaises(ValueError):
            load_cases(manifest(), {OPERATOR: TOKENS[OPERATOR]})

    def test_requires_same_resource_positive_control_and_distinct_credentials(self):
        config = manifest()
        config["cases"][-1]["query"]["receivingId"] = 999
        with self.assertRaises(ValueError):
            load_cases(config, TOKENS)
        with self.assertRaises(ValueError):
            load_cases(manifest(), {OPERATOR: "same-token", RESTRICTED: "same-token"})

    def test_records_only_sanitized_evidence(self):
        cases = load_cases(manifest(), TOKENS)
        reports = run_checks(cases, lambda path, token: (
            (403, {"result": False, "data": None, "message": "fixture-only"})
            if path.endswith("=101") and token == TOKENS[RESTRICTED] else success(200, path, token)
        ))
        self.assertTrue(all(row["passed"] for row in reports))
        evidence = json.dumps(reports)
        for private in ("synthetic-operator-token", "fixture-only", "receivingId"):
            self.assertNotIn(private, evidence)

    def test_wrong_record_or_http_authentication_failure_cannot_pass(self):
        cases = load_cases(manifest(), TOKENS)
        for status, payload in [(401, None), (403, {"result": False, "data": {"receivingId": 101}}),
                                (200, {"result": True, "data": {"receivingId": 999}})]:
            with self.subTest(status=status):
                reports = run_checks(cases, lambda path, token: (
                    (status, payload) if token == TOKENS[RESTRICTED] else success(200, path, token)
                ))
                self.assertFalse(reports[-1]["passed"])

    def test_denial_fails_when_same_actor_positive_control_does_not_pass(self):
        cases = load_cases(manifest(), TOKENS)
        reports = run_checks(cases, lambda path, token: (
            (403, {"result": False, "data": None}) if token == TOKENS[RESTRICTED] else success(200, path, token)
        ))
        self.assertFalse(reports[-1]["passed"])
        self.assertEqual(reports[-1]["reason"], "positive-control-failed")

    def test_unexpected_receipt_success_reports_only_whether_target_was_returned(self):
        cases = load_cases(manifest(), TOKENS)
        row = run_checks(cases, lambda path, token: success(200, path, token))[-1]
        self.assertFalse(row["passed"])
        self.assertTrue(row["returned_requested_record"])
        self.assertNotIn("receivingId", json.dumps(row))

    def test_chat_denial_requires_a_boolean_capability(self):
        config = manifest()
        config["cases"] = [
            {"id": case["id"], "operation": "chat-capabilities", "token_env": case["token_env"],
             "query": {"branchId": case["query"]["receivingId"], "roleId": 1}, "expected": case["expected"]}
            for case in config["cases"]
        ]
        cases = load_cases(config, TOKENS)
        for disabled, expected_pass in [(False, True), (0, False)]:
            with self.subTest(disabled=disabled):
                results = run_checks(cases, lambda path, token: (200, {
                    "result": True, "data": {"canUseChat": disabled if path.endswith("branchId=101&roleId=1")
                    and token == TOKENS[RESTRICTED] else True},
                }))
                self.assertEqual(results[-1]["passed"], expected_pass)

    def test_reads_loopback_get_without_following_redirects(self):
        from verify_permissions import loopback_read

        received = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                received.append((self.path, self.headers.get("Authorization")))
                self.send_response(302)
                self.send_header("Location", "http://example.invalid/should-not-be-contacted")
                self.end_headers()

            def log_message(self, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                status, _ = loopback_read(server.server_port, "/api/Store/getStockReceivingDetails?receivingId=101", TOKENS[OPERATOR])
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(status, 302)
        self.assertEqual(received, [("/api/Store/getStockReceivingDetails?receivingId=101", f"Bearer {TOKENS[OPERATOR]}")])


if __name__ == "__main__":
    unittest.main()
