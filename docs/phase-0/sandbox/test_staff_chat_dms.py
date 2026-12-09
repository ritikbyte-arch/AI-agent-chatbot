import json
import unittest

from staff_chat_dms import FILE_BYTES, FILE_NAME, matches


class StaffChatDmsTests(unittest.TestCase):
    def test_success_requires_exact_fixture_and_file_headers(self):
        headers = {"content-type": "application/pdf", "content-disposition": f"attachment; filename={FILE_NAME}",
                   "x-content-type-options": "nosniff"}
        self.assertTrue(matches(200, 200, headers, FILE_BYTES))
        self.assertFalse(matches(200, 200, headers, b"unrelated document"))
        self.assertFalse(matches(200, 200, {**headers, "x-content-type-options": ""}, FILE_BYTES))
        renamed = {**headers, "content-disposition": f"attachment; filename=wrong-{FILE_NAME}"}
        self.assertFalse(matches(200, 200, renamed, FILE_BYTES))

    def test_denials_require_expected_status_and_no_attachment_data(self):
        headers = {"content-type": "application/json"}
        safe = json.dumps({"result": False, "data": None}).encode()
        leaked = json.dumps({"result": False, "data": "synthetic metadata"}).encode()
        self.assertTrue(matches(404, 404, headers, safe))
        self.assertFalse(matches(404, 403, headers, safe))
        self.assertFalse(matches(404, 404, headers, leaked))
        metadata = json.dumps({"result": False, "data": None, "fileName": FILE_NAME}).encode()
        self.assertFalse(matches(404, 404, headers, metadata))
        self.assertFalse(matches(404, 404, headers, FILE_BYTES))
        self.assertTrue(matches(401, 401, {}, b""))
        self.assertFalse(matches(404, 404, {}, b""))


if __name__ == "__main__":
    unittest.main()
