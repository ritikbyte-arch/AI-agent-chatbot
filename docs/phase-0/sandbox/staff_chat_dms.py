"""Verify Staff Chat downloads with disposable SQL and an isolated DMS directory."""

import argparse
import hashlib
import http.client
import json
import shutil
import subprocess
import sys
from email.message import Message
from pathlib import Path
from urllib.parse import urlencode

from disposable_sql import (DMS_MODULES, SERVER, disposable_database, fixture_ddl, read_catalog, synthetic_token,
                            validate_modules)
from verify import isolated_api


FILE_BYTES = b"%PDF-1.4\n% synthetic attachment\n%%EOF\n"
FILE_NAME = "synthetic-attachment.pdf"
SAVED_AS = "10000000000040008000000000000002.pdf"


def seed_dms(root):
    attachments = root / "StaffChatAttachments"
    attachments.mkdir(parents=True)
    (attachments / SAVED_AS).write_bytes(FILE_BYTES)


def matches(expected, status, headers, body):
    if expected != status:
        return False
    media_type = headers.get("content-type", "").split(";", 1)[0]
    if expected == 200:
        metadata = Message()
        metadata["Content-Disposition"] = headers.get("content-disposition", "")
        return (media_type == "application/pdf" and metadata.get_content_disposition() == "attachment"
                and metadata.get_filename() == FILE_NAME and headers.get("x-content-type-options") == "nosniff"
                and body == FILE_BYTES)
    if not body:
        return status == 401
    if media_type != "application/json":
        return False
    try:
        payload = json.loads(body)
    except ValueError:
        return False
    return (isinstance(payload, dict) and set(payload) <= {"result", "messageType", "message", "data", "errorCode"}
            and payload.get("result") is False and payload.get("data") is None)


def download(port, endpoint, branch, role, conversation, attachment, token):
    query = urlencode({"BranchId": branch, "RoleId": role, "conversationId": conversation, "attachmentId": attachment})
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
    try:
        connection.request("GET", f"/api/Chat/{endpoint}?{query}", headers=headers)
        with connection.getresponse() as response:
            return response.status, {key.lower(): value for key, value in response.getheaders()}, response.read(8193)
    finally:
        connection.close()


def exercise(port, secret):
    primary = synthetic_token(secret, 9101, 7101, 8101)
    participant = synthetic_token(secret, 9101, 7105, 8106)
    outsider = synthetic_token(secret, 9101, 7104, 8104)
    other_branch = synthetic_token(secret, 9101, 7102, 8102)
    other_hospital = synthetic_token(secret, 9102, 7201, 8201)
    revoked = synthetic_token(secret, 9101, 7101, 8105)
    cases = (
        ("authorized-owner", "getChatAttachment", 1101, 5101, 65001, 67001, primary, 200),
        ("authorized-member", "getChatAttachment", 1101, 5101, 65001, 67001, participant, 200),
        ("same-branch-nonmember", "getChatAttachment", 1101, 5104, 65001, 67001, outsider, 404),
        ("other-branch-own-scope", "getChatAttachment", 1102, 5102, 65001, 67001, other_branch, 404),
        ("other-branch-requested-scope", "getChatAttachment", 1101, 5101, 65001, 67001, other_branch, 403),
        ("other-hospital-own-scope", "getChatAttachment", 2201, 5201, 65001, 67001, other_hospital, 404),
        ("wrong-conversation", "getChatAttachment", 1101, 5101, 65002, 67001, primary, 404),
        ("missing-dms-file", "getChatAttachment", 1101, 5101, 65001, 67002, primary, 404),
        ("pdf-on-image-route", "getChatImage", 1101, 5101, 65001, 67001, primary, 404),
        ("logged-out-session", "getChatAttachment", 1101, 5101, 65001, 67001, revoked, 401),
        ("anonymous", "getChatAttachment", 1101, 5101, 65001, 67001, None, 401),
    )
    results = []
    for case, endpoint, branch, role, conversation, attachment, token, expected in cases:
        status, headers, body = download(port, endpoint, branch, role, conversation, attachment, token)
        results.append({"id": case, "expected_status": expected, "status": status,
                        "passed": matches(expected, status, headers, body)})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assembly", type=Path)
    args = parser.parse_args()
    try:
        assembly = args.assembly.resolve(strict=True)
        dotnet = shutil.which("dotnet")
        if dotnet is None or assembly.name != "HISWEBAPI.dll":
            parser.error("Supply the local HISWEBAPI.dll and ensure dotnet is available.")
        catalog = read_catalog(profile="dms")
        modules = validate_modules(catalog["modules"], DMS_MODULES)
        with disposable_database(fixture_ddl(catalog["columns"]), modules, profile="dms") as database:
            connection = (f"Data Source={SERVER};Initial Catalog={database};Integrated Security=True;"
                          "ApplicationIntent=ReadOnly;Connect Timeout=5;Pooling=False;Encrypt=True;TrustServerCertificate=True")
            with isolated_api(dotnet, assembly, connection_string=connection, prepare_dms=seed_dms) as (base, secret):
                cases = exercise(int(base.rsplit(":", 1)[-1]), secret)
    except (OSError, RuntimeError, ValueError, http.client.HTTPException, subprocess.SubprocessError) as error:
        print(f"DMS fixture verification stopped: {error}", file=sys.stderr)
        return 2
    passed = all(case["passed"] for case in cases)
    print(json.dumps({"passed": passed, "scope": "disposable SQL and synthetic DMS root on loopback",
                      "assembly_sha256": hashlib.sha256(assembly.read_bytes()).hexdigest(),
                      "procedure_sha256": DMS_MODULES["S_GetChatAttachment"], "cases": cases}, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
