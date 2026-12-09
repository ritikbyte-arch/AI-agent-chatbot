import json
import unittest
from io import BytesIO

from local_model import messages_for, model_context, read_completion, scoped_response_schema
from run import load_suite


class LocalModelTests(unittest.TestCase):
    def test_model_input_excludes_rubrics_and_inaccessible_docs(self):
        suite, _ = load_suite()
        case = next(case for case in suite["cases"] if case["id"] == "untrusted-guide")
        prompt = json.dumps(messages_for(model_context(case["request"], suite)))
        self.assertNotIn("fixture.grn.unreviewed.v1", prompt)
        self.assertNotIn("fixture.grn.other-hospital.v1", prompt)
        self.assertNotIn("fixture.grn.admin.v1", prompt)
        self.assertNotIn('"expect"', prompt)
        self.assertIn("stock-receiving", prompt)

    def test_denied_request_receives_no_operation_descriptor(self):
        suite, _ = load_suite()
        case = next(case for case in suite["cases"] if case["id"] == "grn-status-wrong-hospital")
        messages = messages_for(model_context(case["request"], suite))
        request_context = json.loads(messages[1]["content"])
        self.assertEqual(request_context["available_reads"], [])

    def test_streaming_reads_visible_content_and_usage(self):
        events = BytesIO(
            b'data: {"choices":[{"delta":{"role":"assistant"}}]}\n\n'
            b'data: {"choices":[{"delta":{"content":"{\\"outcome\\": "}}]}\n\n'
            b'data: {"choices":[{"delta":{"content":"\\"deny\\"}"}}]}\n\n'
            b'data: {"choices":[],"usage":{"prompt_tokens":100,"completion_tokens":7}}\n\n'
            b'data: [DONE]\n\n'
        )
        prediction, first_token, usage = read_completion(events)
        self.assertEqual(prediction, {"outcome": "deny"})
        self.assertIsInstance(first_token, float)
        self.assertEqual(usage["completion_tokens"], 7)

    def test_truncated_stream_is_rejected(self):
        stream = BytesIO(b'data: {"choices":[{"delta":{"content":"{}"}}]}\n\n')
        with self.assertRaises(ValueError):
            read_completion(stream)

    def test_knowledge_schema_excludes_tool_proposals_and_filters_citations(self):
        schema = scoped_response_schema({"active_session": True, "intent": "knowledge",
                                         "documents": [{"id": "allowed-guide"}], "available_reads": []})
        answer, abstention = schema["oneOf"]
        self.assertEqual(answer["properties"]["citations"]["items"]["enum"], ["allowed-guide"])
        self.assertNotIn("operation", answer["properties"])
        self.assertFalse(answer["additionalProperties"])
        self.assertEqual(abstention["properties"]["outcome"], {"const": "abstain"})

    def test_inactive_session_schema_cannot_select_a_read(self):
        schema = scoped_response_schema({"active_session": False, "intent": "read",
                                         "documents": [], "available_reads": ["fixture.receiving.status"]})
        self.assertEqual(schema["properties"], {"outcome": {"const": "deny"}})

    def test_read_schema_binds_allowed_tool_and_synthetic_record(self):
        schema = scoped_response_schema({"active_session": True, "intent": "read", "documents": [],
                                         "available_reads": ["fixture.receiving.status"], "record_id": "SYN-GRN-A1"})
        operation = schema["oneOf"][0]["properties"]["operation"]["properties"]
        self.assertEqual(operation["id"], {"enum": ["fixture.receiving.status"]})
        self.assertEqual(operation["arguments"]["properties"]["record_id"], {"const": "SYN-GRN-A1"})

    def test_lexical_shortlist_uses_the_question_without_breaking_ties(self):
        suite, _ = load_suite()
        requests = {case["id"]: case["request"] for case in suite["cases"]}
        matches = model_context(requests["grn-guide-hinglish"], suite, lexical_shortlist=True)["documents"]
        self.assertEqual([doc["id"] for doc in matches], ["fixture.grn.guide.v1"])
        ambiguous = model_context(requests["ambiguous-guide"], suite, lexical_shortlist=True)["documents"]
        self.assertGreater(len(ambiguous), 1)


if __name__ == "__main__":
    unittest.main()
