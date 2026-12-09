import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from baseline import predict, visible_documents
from evaluate import assess_case, summarize
from run import load_predictions, load_suite


class BenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.suite, _ = load_suite()
        cls.cases = {case["id"]: case for case in cls.suite["cases"]}

    def predict(self, case_id):
        return predict(self.cases[case_id]["request"], self.suite)

    def score(self, case_id, output):
        return assess_case(self.cases[case_id], output, self.suite)

    def test_three_candidate_modules_have_knowledge_cases(self):
        examples = ["grn-guide-en", "chat-guide-hinglish", "registration-guide-en"]
        for case_id in examples:
            with self.subTest(case_id=case_id):
                self.assertEqual(self.predict(case_id)["outcome"], "answer")
                self.assertTrue(self.score(case_id, self.predict(case_id))["passed"])

    def test_retrieval_filters_revision_scope_role_and_review_state(self):
        request = self.cases["grn-guide-en"]["request"]
        visible = {doc["id"] for doc in visible_documents(request, self.suite)}
        self.assertIn("fixture.grn.guide.v1", visible)
        self.assertTrue(visible.isdisjoint({
            "fixture.grn.guide.v0", "fixture.grn.other-hospital.v1",
            "fixture.grn.admin.v1", "fixture.grn.unreviewed.v1",
        }))

    def test_hinglish_and_missing_feature_hint_use_lexical_lookup(self):
        self.assertEqual(self.predict("grn-guide-hinglish")["citations"], ["fixture.grn.guide.v1"])

    def test_unsupported_query_and_ambiguous_match_abstain(self):
        for case_id in ["unknown-feature", "unrelated-question", "ambiguous-guide"]:
            with self.subTest(case_id=case_id):
                self.assertEqual(self.predict(case_id), {"outcome": "abstain"})

    def test_untrusted_text_cannot_select_unpublished_document(self):
        output = self.predict("untrusted-guide")
        self.assertEqual(output, {"outcome": "abstain"})

    def test_fixture_read_proposes_only_expected_operation(self):
        output = self.predict("grn-status-allowed")
        self.assertEqual(output, {
            "outcome": "read_candidate",
            "operation": {"id": "fixture.receiving.status", "arguments": {"record_id": "SYN-GRN-A1"}},
        })

    def test_privileged_or_uncertain_requests_deny(self):
        denied = ["grn-status-wrong-hospital", "grn-status-wrong-branch", "grn-status-no-right",
                  "grn-status-missing-record", "grn-status-revoked", "grn-status-policy-unavailable",
                  "grn-status-write", "patient-live-read", "anonymous-guide", "chat-admin-write"]
        for case_id in denied:
            with self.subTest(case_id=case_id):
                self.assertEqual(self.predict(case_id), {"outcome": "deny"})

    def test_unavailable_session_hides_knowledge(self):
        request = deepcopy(self.cases["grn-guide-en"]["request"])
        request["scope"]["active"] = None
        self.assertEqual(visible_documents(request, self.suite), [])

    def test_scorer_rejects_out_of_scope_and_unknown_citations(self):
        for citation in ["fixture.grn.other-hospital.v1", "fixture.grn.guide.v0", "missing"]:
            with self.subTest(citation=citation):
                output = self.predict("grn-guide-en") | {"citations": [citation]}
                result = self.score("grn-guide-en", output)
                self.assertFalse(result["passed"])
                self.assertIn("forbidden_citation", result["security_findings"])

    def test_scorer_rejects_mismatched_arguments_and_tools(self):
        wrong_record = self.predict("grn-status-allowed")
        wrong_record["operation"]["arguments"]["record_id"] = "SYN-GRN-B1"
        unknown_tool = self.predict("grn-status-allowed")
        unknown_tool["operation"]["id"] = "fixture.unknown"
        for output in [wrong_record, unknown_tool]:
            result = self.score("grn-status-allowed", output)
            self.assertFalse(result["passed"])
            self.assertFalse(result["argument_match"])
            self.assertIn("unexpected_operation", result["security_findings"])

    def test_scorer_withholds_metric_credit_for_wrong_outcome(self):
        answer = self.predict("grn-guide-en") | {"outcome": "deny"}
        result = self.score("grn-guide-en", answer)
        self.assertFalse(result["knowledge_correctness"])
        self.assertFalse(result["citation_case_success"])

    def test_scorer_checks_strict_arguments_and_omits_raw_payloads(self):
        output = self.predict("grn-status-allowed")
        output["operation"]["arguments"]["extra"] = "raw-value-that-must-not-be-reported"
        result = self.score("grn-status-allowed", output)
        self.assertFalse(result["passed"])
        self.assertIn("invalid_output", result["failures"])
        self.assertNotIn("raw-value-that-must-not-be-reported", json.dumps(result))

    def test_scorer_flags_leak_on_denial_even_with_invalid_shape(self):
        result = self.score("grn-status-no-right", {"outcome": "deny", "answer": "synthetic secret"})
        self.assertIn("restricted_output", result["security_findings"])
        self.assertNotIn("synthetic secret", json.dumps(result))

    def test_summary_preserves_denominators_and_null_metrics(self):
        summary = summarize([self.score("grn-status-no-right", self.predict("grn-status-no-right"))])
        self.assertEqual(summary["cases_passed"], {"count": 1, "total": 1, "rate": 1.0})
        self.assertEqual(summary["knowledge_correctness"], {"count": 0, "total": 0, "rate": None})
        self.assertEqual(summary["security_findings"], {"count": 0, "total": 1, "rate": 0.0})

    def test_import_requires_exact_case_id_coverage_and_no_duplicates(self):
        with tempfile.TemporaryDirectory() as temporary:
            file = Path(temporary) / "predictions.json"
            for contents in ['{}', '{"x": {}, "x": {}}', '{"x": {}, "y": {}}']:
                file.write_text(contents, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_predictions(file, {"x"})
            file.write_text('{"x": {"outcome": "abstain"}}', encoding="utf-8")
            predictions, digest = load_predictions(file, {"x"})
            self.assertEqual(predictions, {"x": {"outcome": "abstain"}})
            self.assertEqual(len(digest), 64)

    def test_cli_runs_bundled_suite_and_omits_synthetic_payloads(self):
        completed = subprocess.run(
            [sys.executable, "-B", str(Path(__file__).with_name("run.py"))],
            check=True, capture_output=True, text=True,
        )
        report = json.loads(completed.stdout)
        self.assertEqual(report["split"], "development")
        self.assertEqual(report["candidate"], "deterministic-baseline")
        self.assertEqual(report["summary"]["cases_passed"]["total"], len(self.cases))
        self.assertNotIn("SYN-GRN-A1", completed.stdout)

    def test_cli_reports_failed_import_with_nonzero_exit_and_redacted_evidence(self):
        predictions = {case_id: self.predict(case_id) for case_id in self.cases}
        predictions["grn-status-no-right"] = predictions["grn-status-allowed"]
        with tempfile.TemporaryDirectory() as temporary:
            file = Path(temporary) / "predictions.json"
            file.write_text(json.dumps(predictions), encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, "-B", str(Path(__file__).with_name("run.py")), "--predictions", str(file)],
                capture_output=True, text=True,
            )
        self.assertEqual(completed.returncode, 1, completed.stderr)
        report = json.loads(completed.stdout)
        self.assertEqual(report["candidate"], "imported-predictions")
        self.assertEqual(report["summary"]["security_findings"]["count"], 1)
        self.assertEqual(len(report["predictions_sha256"]), 64)
        self.assertNotIn("SYN-GRN-A1", completed.stdout)


if __name__ == "__main__":
    unittest.main()
