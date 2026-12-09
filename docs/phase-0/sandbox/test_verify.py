import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from verify import sandbox_environment, snapshot_contracts


class SandboxVerificationTests(unittest.TestCase):
    def test_runtime_contract_preserves_missing_operation_id_and_response_schema(self):
        swagger = {"paths": {"/api/Patient/getPatientMaster": {"get": {
            "parameters": [{"name": "branchId", "in": "query", "schema": {"type": "integer"}}],
            "responses": {"200": {"description": "OK"}},
        }}}}
        row, = snapshot_contracts(swagger, [("GET", "/api/patient/getPatientMaster")])
        self.assertEqual(row["path"], "/api/Patient/getPatientMaster")
        self.assertIsNone(row["operation_id"])
        self.assertEqual(row["response_schemas"], {"200": {}})
        self.assertEqual(row["parameters"][0]["name"], "branchId")

    def test_runtime_contract_reports_absent_method(self):
        swagger = {"paths": {"/api/Patient/getPatientMaster": {"get": {}}}}
        row, = snapshot_contracts(swagger, [("POST", "/api/Patient/getPatientMaster")])
        self.assertFalse(row["found"])

    def test_child_environment_isolates_application_profiles_and_runtime_config(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.dict("os.environ", {
                "SystemRoot": r"C:\Windows", "APPDATA": "user-profile",
                "ConnectionStrings__ConnectionString": "inherited-sql",
                "JwtSettings__SecretKey": "inherited-key", "ASPNETCORE_URLS": "http://0.0.0.0:5000",
                "HTTP_PROXY": "inherited-proxy",
            }):
                child = sandbox_environment(root)
            for key in ("ConnectionStrings__ConnectionString", "JwtSettings__SecretKey", "ASPNETCORE_URLS", "HTTP_PROXY"):
                self.assertNotIn(key, child)
            self.assertEqual(child["APPDATA"], str(root))
            self.assertEqual(child["LOCALAPPDATA"], str(root))
            self.assertEqual(child["ASPNETCORE_ENVIRONMENT"], "Development")


if __name__ == "__main__":
    unittest.main()
