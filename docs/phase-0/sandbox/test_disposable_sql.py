import base64
import copy
import hashlib
import json
import unittest
from unittest.mock import patch

from disposable_sql import TABLES, database_name, fixture_ddl, message_fixture_returned, validate_modules
from disposable_sql import session_evidence


class DisposableSqlTests(unittest.TestCase):
    def test_target_name_is_reserved_for_a_generated_database(self):
        self.assertEqual(database_name("0123456789abcdef"), "HIS_AI_P0_0123456789abcdef")
        for forbidden in ("GWT_HIS_API", "master", "0123456789abcdef];DROP", "1234"):
            with self.subTest(forbidden=forbidden), self.assertRaises(ValueError):
                database_name(forbidden)

    def test_fixture_projection_preserves_text_and_amount_types(self):
        columns = [{"table": table, "name": "Amount", "type": "decimal", "bytes": 9,
                    "precision": 16, "scale": 3} for table in TABLES]
        columns.append({"table": TABLES[0], "name": "Name", "type": "nvarchar", "bytes": 80,
                        "precision": 0, "scale": 0})
        ddl = fixture_ddl(columns)
        self.assertIn("[Name] nvarchar(40) NULL", ddl)
        self.assertIn("[Amount] decimal(16,3) NULL", ddl)
        self.assertNotIn("INSERT", ddl)
        with self.assertRaises(ValueError):
            fixture_ddl(columns[:-2])

    def test_unreviewed_definition_cannot_enter_disposable_database(self):
        definition = "CREATE PROCEDURE dbo.S_Test AS SELECT 1;"
        digest = hashlib.sha256(definition.encode("utf-16le")).hexdigest()
        modules = [{"name": "S_Test", "definition": definition, "digest": digest}]
        self.assertEqual(validate_modules(modules, {"S_Test": digest}), {"S_Test": definition})
        modified = copy.deepcopy(modules)
        modified[0]["definition"] = "CREATE PROCEDURE dbo.S_Test AS SELECT 2;"
        with self.assertRaises(ValueError):
            validate_modules(modified, {"S_Test": digest})

    def test_chat_schema_preserves_binary_guid_and_timestamp_types(self):
        columns = [{"table": table, "name": "Id", "type": "int", "bytes": 4,
                    "precision": 10, "scale": 0} for table in TABLES]
        columns.extend([
            {"table": "ChatMessageDetails", "name": "ClientId", "type": "uniqueidentifier", "bytes": 16},
            {"table": "ChatMessageDetails", "name": "MessageTime", "type": "datetime2", "bytes": 6, "scale": 3},
            {"table": "ChatImageAttachment", "name": "Image", "type": "varbinary", "bytes": -1},
            {"table": "ChatImageAttachment", "name": "Digest", "type": "binary", "bytes": 32},
        ])
        ddl = fixture_ddl(columns)
        self.assertIn("[ClientId] uniqueidentifier NULL", ddl)
        self.assertIn("[MessageTime] datetime2(3) NULL", ddl)
        self.assertIn("[Image] varbinary(max) NULL", ddl)
        self.assertIn("[Digest] binary(32) NULL", ddl)

    def test_message_evidence_requires_the_exact_synthetic_conversation_and_message(self):
        message = {"id": "66001", "conversationId": "65001", "text": "Synthetic membership check only."}
        envelope = {"result": True, "data": {"items": [message]}}
        self.assertTrue(message_fixture_returned(200, envelope))
        self.assertFalse(message_fixture_returned(403, envelope))
        self.assertFalse(message_fixture_returned(200, {"result": True, "data": {"items": []}}))
        wrong_conversation = {**message, "conversationId": "65002"}
        self.assertFalse(message_fixture_returned(200, {"result": True, "data": {"items": [wrong_conversation]}}))

    def test_session_checks_change_only_the_synthetic_session_or_expiration(self):
        claims = []

        def read(port, path, token):
            self.assertEqual(port, 12345)
            self.assertEqual(path, "/api/Chat/getChatCapabilities?branchId=1101&roleId=5101")
            body = token.split(".")[1]
            claims.append(json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))))
            if len(claims) == 1:
                return 200, {"result": True, "data": {"canUseChat": True}}
            return 401, None

        with patch("disposable_sql.loopback_read", side_effect=read), patch("disposable_sql.time.time", return_value=1000):
            rows = session_evidence(12345, "synthetic-test-key")
        self.assertEqual([row["id"] for row in rows], ["active-synthetic-session", "revoked-synthetic-session",
                                                       "expired-synthetic-session"])
        self.assertTrue(all(row["passed"] for row in rows))
        active, revoked, expired = (self.without_token_id(token_claims) for token_claims in claims)
        self.assertEqual(revoked, {**active, "sessionId": "8105"})
        self.assertEqual(expired, {**active, "exp": 940})

    def test_session_denials_require_a_passing_control_and_an_empty_response(self):
        with patch("disposable_sql.loopback_read", return_value=(401, None)) as read:
            rows = session_evidence(12345, "synthetic-test-key")
        self.assertEqual(read.call_count, 1)
        self.assertFalse(any(row["passed"] for row in rows))
        control = (200, {"result": True, "data": {"canUseChat": True}})
        with patch("disposable_sql.loopback_read", side_effect=[control, (401, {"data": "fixture"}), (401, None)]):
            rows = session_evidence(12345, "synthetic-test-key")
        self.assertEqual([row["passed"] for row in rows], [True, False, True])

    @staticmethod
    def without_token_id(claims):
        return {key: value for key, value in claims.items() if key != "jti"}


if __name__ == "__main__":
    unittest.main()
