"""Collect API contract and anonymous-denial evidence from an isolated HIS build."""

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


PORT_PATTERN = re.compile(r"Now listening on: http://127\.0\.0\.1:(\d+)\s")
READS = (
    "/api/User/getUserTabAndSubMenuMapping",
    "/api/Doctor/getDoctorDepartmentList",
    "/api/Lab/getAllSampleTypeMaster",
    "/api/Home/getCompanySettings",
    "/api/Admin/roleMasterList",
    "/api/Store/getStockReceivingList",
    "/api/Store/getStockReceivingDetails",
    "/api/Chat/getChatCapabilities",
    "/api/Chat/getChatMessages",
    "/api/Patient/getPatientMaster",
    "/api/Patient/searchPatientMaster",
)
WRITES = (
    "/api/Store/saveStockReceiving",
    "/api/Patient/createUpdatePatientMaster",
)
HUB = "/api/Chat/hub"


class DenyRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def sandbox_environment(root):
    env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR", "PATH") if key in os.environ}
    for key in ("APPDATA", "LOCALAPPDATA", "TEMP", "TMP"):
        env[key] = str(root)
    env["ASPNETCORE_ENVIRONMENT"] = "Development"
    env["DOTNET_CLI_TELEMETRY_OPTOUT"] = "1"
    return env


def snapshot_contracts(swagger, expected_operations):
    paths = {path.casefold(): (path, methods) for path, methods in swagger["paths"].items()}
    snapshots = []
    for method, path in expected_operations:
        effective_path, methods = paths.get(path.casefold(), (path, {}))
        operation = methods.get(method.lower())
        row = {"method": method, "path": effective_path, "found": operation is not None}
        if operation is not None:
            row |= {
                "operation_id": operation.get("operationId"),
                "parameters": operation.get("parameters", []),
                "request_schemas": content_schemas(operation.get("requestBody", {})),
                "response_schemas": {code: content_schemas(response) for code, response in operation.get("responses", {}).items()},
            }
        snapshots.append(row)
    return snapshots


def content_schemas(metadata):
    return {mime: content.get("schema") for mime, content in metadata.get("content", {}).items()}


def request(opener, base, route, authorization=None):
    headers = {"Authorization": authorization} if authorization is not None else {}
    try:
        with opener.open(Request(base + route, headers=headers), timeout=10) as response:
            return response.status, response.read()
    except HTTPError as error:
        return error.code, b""


def wait_for_loopback(process, log_path):
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline and process.poll() is None:
        log = log_path.read_text(encoding="utf-8", errors="replace")
        match = PORT_PATTERN.search(log)
        if match:
            return f"http://127.0.0.1:{match[1]}"
        time.sleep(0.1)
    raise RuntimeError("The isolated API did not start on loopback.")


@contextmanager
def isolated_api(dotnet, assembly, *, connection_string="", prepare_dms=None, redis_port=None, chat_port=None,
                 frontend_port=None, disposable_write_catalog=None):
    for port in (redis_port, chat_port, frontend_port):
        if port is not None and (type(port) is not int or not 1 <= port <= 65535):
            raise ValueError("The synthetic cache and origin require valid loopback ports.")
    redis_configuration = (f"127.0.0.1:{redis_port},abortConnect=false,connectTimeout=1000,syncTimeout=1000"
                           if redis_port is not None else "")
    address = f"http://127.0.0.1:{chat_port or 0}"
    with tempfile.TemporaryDirectory(prefix="his-api-smoke-") as directory:
        root = Path(directory)
        if prepare_dms is not None:
            prepare_dms(root / "dms")
        secret = secrets.token_urlsafe(48)
        settings = {
            "ConnectionStrings": {"ConnectionString": connection_string},
            "Redis": {"Configuration": redis_configuration},
            "DMS": {"RootPath": str(root / "dms")},
            "JwtSettings": {"SecretKey": secret, "Issuer": "his-smoke", "Audience": "his-smoke"},
            "Logging": {"LogLevel": {"Default": "Warning", "Microsoft.Hosting.Lifetime": "Information"}},
        }
        if disposable_write_catalog is not None:
            settings["HisAi"] = {"DisposableWriteCatalog": disposable_write_catalog}
        origins = [f"http://127.0.0.1:{port}" for port in (chat_port, frontend_port) if port is not None]
        if origins:
            settings["AllowedOrigins"] = origins
        (root / "appsettings.json").write_text(json.dumps(settings), encoding="utf-8")
        (root / "log4net.config").write_text('<log4net><root><level value="OFF"/></root></log4net>', encoding="utf-8")
        log_path = root / "host.log"
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        with log_path.open("wb") as log:
            process = subprocess.Popen(
                [dotnet, str(assembly), "--contentRoot", str(root), "--urls", address],
                cwd=root, env=sandbox_environment(root), stdout=log, stderr=subprocess.STDOUT, creationflags=flags,
            )
            try:
                yield wait_for_loopback(process, log_path), secret
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)


def run_smoke(dotnet, assembly):
    with isolated_api(dotnet, assembly) as (base, _):
        opener = build_opener(ProxyHandler({}), DenyRedirects())
        status, body = request(opener, base, "/swagger/v1/swagger.json")
        expected = [("GET", path) for path in READS] + [("POST", path) for path in WRITES]
        contracts = snapshot_contracts(json.loads(body), expected) if status == 200 else []
        challenges = [
            {"path": path, "anonymous": request(opener, base, path)[0],
             "invalid_bearer": request(opener, base, path, "Bearer invalid-local-verification-token")[0]}
            for path in READS + (HUB,)
        ]

    return {
        "scope": "loopback build smoke, no database or Redis connection",
        "assembly_sha256": hashlib.sha256(assembly.read_bytes()).hexdigest(),
        "swagger_status": status,
        "contracts": contracts,
        "challenges": challenges,
        "passed": status == 200 and all(row["found"] for row in contracts)
        and all(row["anonymous"] == row["invalid_bearer"] == 401 for row in challenges),
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("assembly", type=Path, help="Path to the locally built HISWEBAPI.dll.")
    args = cli.parse_args()
    dotnet = shutil.which("dotnet")
    assembly = args.assembly.resolve(strict=True)
    if not dotnet or assembly.name != "HISWEBAPI.dll":
        cli.error("A local dotnet installation and built HISWEBAPI.dll are required.")
    try:
        report = run_smoke(dotnet, assembly)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Isolated API verification failed ({type(error).__name__}).", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
