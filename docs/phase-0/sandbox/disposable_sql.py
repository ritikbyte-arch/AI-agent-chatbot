"""Run scope checks against a disposable SQL catalog and a loopback HIS API."""

import argparse
import base64
import hashlib
import hmac
import json
import re
import secrets
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from verify import isolated_api
from verify_permissions import load_cases, loopback_read, run_checks


SERVER = r"lpc:.\SQLEXPRESS"
CATALOG_SOURCE = "GWT_HIS_API"
TABLES = (
    "BranchMaster", "ChatBranchAuthorizationMaster", "ChatContactPolicyMapping", "ChatConversationMaster",
    "ChatConversationMemberMapping", "ChatImageAttachment", "ChatMessageDetails", "ChatMessageReaction",
    "ChatStaffRightMapping", "CompanySettings", "FinancialTransactionDetails",
    "ResponseMessageMaster", "RoleMaster", "ServiceItemMaster", "Stock", "StockReceiving",
    "UserLoginSessions", "UserMaster", "UserRightsMaster", "UserRoleMapping", "VendorMaster",
)
# Exact read-only definitions reviewed during Phase 0. A source change requires review before reuse.
REVIEWED_MODULES = {
    "fn_ChatGrantedRoles": "c9728e2713ee95c1e56a68ed874713131055cef512f825e6b7129cc5c0ceecde",
    "fn_ChatScopeAccess": "20543ef0314a727b05a8f4b750a91b429a02f166fb3fce79baa1e242bdfaafd0",
    "fn_ChatPeerAccess": "3f17eaa892620b1655cf5b65e016fd0bce7506e30b3c3e95ed1766bd8cd7a623",
    "fn_ChatReadableConversations": "58798fc885a46006891dc1d2ddf3258a32a64f35ef5e1b08daf9f6f8c0859add",
    "v_ChatMessageContent": "d4649343e2903a6bf2711503c41d93c3f4cac16a1318dcf1d53f03e2494f23da",
    "S_ChatResolveScope": "803fe66070006bde4c9ac3d1883acc5ce1d3c721f7e0128d41381fd7cbcaf713",
    "S_GetChatMessages": "960f2701705e1a2e5608ba659151abccba1b5c4a0c2d0e92a6f980bb7b9c45ad",
    "S_GetAllResponseMessages": "84f412bb747182ff5d11ab32062088ab115f5d509187072034ee4ebbd81cf8d4",
    "S_GetCompanySettingsDetail": "ca6752af865ec213ba630098dd68195202ce094c1d765acfff6cc9745131d6de",
    "S_GetStockReceivingDetails": "159c9aeb460960b8b6bf8571765a65cc3556e6e6b3c5a5b17a7f697f3f1bae74",
    "S_GetUserLoginSessionStatus": "2b66002edf552673afddc4a50bfd113f01a7f133ce93abb2c2aec596170c4ed1",
}
DMS_MODULES = REVIEWED_MODULES | {
    "S_GetChatAttachment": "dbe24c4641afb83942ebc8b92da40ef135f4c2c11758bd45a8a0d737e17d0f88",
}
NOTIFICATION_MODULES = {
    "sp_GetMailServerConfiguration": "ba8ac5823e726fea44fbb8be99b652e2b838209b5ea617619826909913d64deb",
    "sp_GetSMSAPIConfiguration": "60591604f527085f7b3f3cd00618071dc78b356d5ee38827c571e4b389b5b874",
}
CACHE_MODULES = REVIEWED_MODULES | NOTIFICATION_MODULES | {
    "U_UserLoginSession": "90e3c3e35f2f6e200445005654a3057f95a4e81ceab297b7e0490f6fdb119828",
    "U_InvalidateRefreshToken": "9119b07d368cb175c44d906672840bc15d104801852d27abc47ed6687b1b2e25",
    "I_ChatSocketTicket": "d2e3aa046809e479549c4a37e3f879b03b00c48234a15051f866f811e455bb9c",
    "D_ConsumeChatSocketTicket": "0dc88980d121420318276c677ff445b60d72821b4bf70f416eaac3dbd876a08b",
    "S_ChatVisibleConversations": "adf6161d9d0bf210d990350364e4fd7ee3eae2e649bcd26fdd7e4ef81f8f1e89",
    "S_ChatConversationAccess": "1af4cd2a0dcee84532bcf0488411fadd49a08a9b7594e0d1e8804e6568589068",
}
CACHE_TABLES = TABLES + ("MailServerConfiguration", "SMSAPIConfiguration", "UserRefreshTokens", "ChatSocketTicket")
LANDING_MODULES = REVIEWED_MODULES | NOTIFICATION_MODULES | {
    "S_GetActiveBranchList": "0e114608cb533567debdb97a3684f4136b469ba974e75b3c3130008592706f54",
    "S_GetCompanyBranding": "af05447b2d8ceda9be229b2e667ff6fdb471403c49339990a10920ccbc202a99",
}
LANDING_TABLES = TABLES + ("MailServerConfiguration", "SMSAPIConfiguration", "CompanyBrandingImage")
LOGIN_MODULES = LANDING_MODULES | {
    "S_UserLogin": "c663dca27f463f37b9b29e209b2ba267115c7a51c47c47d9db9bb170515a07b7",
    "I_UserLoginSession": "3896cd0da7e6815dd648bb3a8fca4abc3dfbf562d2684bed27ede697c12f78e2",
    "U_UserLoginSession": CACHE_MODULES["U_UserLoginSession"],
    "U_InvalidateRefreshToken": CACHE_MODULES["U_InvalidateRefreshToken"],
    "S_GetUserRoles": "2d7f89433beaa64a965cfbaf842648428a32ad14e3ffba9a91bb71e8b24d69f8",
    "S_GetRoleIconList": "ba65c6e7edf52742f01be69ed2b6ab15e146aceac226c783027544bf4a55f9f1",
    "S_GetUSerAccessRights": "c444b1581dc11e7377215ff09e9faa9e168b92a8b65c859f24cf041f83a47986",
    "S_GetBranchAccessRights": "595f8740d61f9420951735b38f95a76e2a1da7fed10e526c897e8dffeae82314",
    "S_UserTabAndSubMenuMapping": "0c19c9fd55f47c1e414da4bb1c6a4865ecece2dd248f1e9878e945878bee88f8",
    "S_GetCompanySettings": "aeee9ad0c986810bd9376142dd47fc9893392714f910b07c0a67f82d2e1b6e97",
    "fn_ChatConversationSummaries": "acc64f57f6d8220f01a038b2ec41c4cad515525aa13f2244d5dde5dbe9e5dc11",
    "S_GetChatConversations": "5d37893dff01d2e7cea93502c761ad6fd3469911cde9ff8ef5e3239d12211b45",
    "I_ChatSocketTicket": CACHE_MODULES["I_ChatSocketTicket"],
    "D_ConsumeChatSocketTicket": CACHE_MODULES["D_ConsumeChatSocketTicket"],
    "S_ChatVisibleConversations": CACHE_MODULES["S_ChatVisibleConversations"],
    "S_GetChatConversationPresence": "4b5050befc98d60636aeeae8854edf5e7908d61520393bae3cd63caef635af69",
}
LOGIN_TABLES = LANDING_TABLES + (
    "UserRefreshTokens", "RoleIconMaster", "UserWisefavoriteRoleMapping", "UserRightMapping", "BranchRightsMaster",
    "BranchRightMapping", "NavigationTabMaster", "NavigationSubMenuMaster", "UserMenuMaster", "FaIconMaster",
    "RoleWiseUserFavoriteSubMenuMapping", "ChatSocketTicket",
)
DASHBOARD_MODULES = LANDING_MODULES | {
    "S_DashBoard_States": "e97dbbf0538bafba0cf69cd16fa0eeefb75ecf6a4faa7ea82efbfc79b37f34c2",
    "S_GetUserRoles": LOGIN_MODULES["S_GetUserRoles"],
    "S_GetRoleIconList": LOGIN_MODULES["S_GetRoleIconList"],
}
DASHBOARD_COLUMNS = {
    "DoctorAppointments": {"BranchId", "IsCancel", "DateTime"},
    "PatientVisitDetails": {"BranchId", "IsCancel", "AdmissionDate", "DischargeDate"},
    "Receipts": {"BranchId", "IsCancel", "Amount", "CreatedBy", "CreatedOn", "BillId", "IsExpenseReceipt"},
    "FinancialTransactions": {"BillId", "TnxTypeId", "FTID"},
    "PatientInvestigationDetails": {"BranchId", "InvestigationId", "IsSampleCollected", "IsSampleRejected", "CreatedOn",
                                    "SampleCollectedOn", "IsResultDone", "ResultDoneOn"},
}
DASHBOARD_TABLES = LANDING_TABLES + ("RoleIconMaster", "UserWisefavoriteRoleMapping", *DASHBOARD_COLUMNS)
PROFILES = {
    "read": (REVIEWED_MODULES, TABLES, ()),
    "dms": (DMS_MODULES, TABLES, ("dms_fixtures.sql",)),
    "cache": (CACHE_MODULES, CACHE_TABLES, ("notification_fixtures.sql", "cache_fixtures.sql")),
    "landing": (LANDING_MODULES, LANDING_TABLES, ("notification_fixtures.sql", "landing_fixtures.sql")),
    "login": (LOGIN_MODULES, LOGIN_TABLES, ("notification_fixtures.sql", "landing_fixtures.sql", "navigation_fixtures.sql")),
    "dashboard": (DASHBOARD_MODULES, DASHBOARD_TABLES, ("notification_fixtures.sql", "dashboard_fixtures.sql")),
}
SCALAR_TYPES = {"bigint", "bit", "date", "datetime", "int", "tinyint", "uniqueidentifier"}


def database_name(nonce):
    if not re.fullmatch(r"[0-9a-f]{16}", nonce):
        raise ValueError("Only a generated disposable catalog name is accepted.")
    return "HIS_AI_P0_" + nonce


def sqlcmd(database, sql):
    executed = subprocess.run(
        ["sqlcmd", "-S", SERVER, "-E", "-C", "-d", database, "-l", "5", "-t", "20",
         "-b", "-r", "1", "-y", "0", "-w", "65535", "-f", "65001"],
        input=sql.encode("utf-8"), capture_output=True, timeout=45,
    )
    if executed.returncode:
        message = executed.stderr.decode("utf-8", errors="replace").strip().splitlines()
        raise RuntimeError(message[-1] if message else "A scoped SQL fixture command failed.")
    return executed.stdout.decode("utf-8-sig")


def sql_json(database, sql):
    output = "".join(sqlcmd(database, sql).splitlines())
    return json.loads(output[output.index("{"):].strip())


def sql_names(identifiers):
    return ",".join(f"N'{name}'" for name in identifiers)


def read_catalog(*, profile="read"):
    reviewed, tables, _ = PROFILES[profile]
    return sql_json(CATALOG_SOURCE, f"""
SET NOCOUNT ON;
SELECT
    JSON_QUERY((SELECT o.name, m.definition, CONVERT(varchar(64), HASHBYTES('SHA2_256', m.definition), 2) AS digest
      FROM sys.objects o JOIN sys.sql_modules m ON m.object_id = o.object_id
      WHERE o.schema_id = SCHEMA_ID(N'dbo') AND o.name IN ({sql_names(reviewed)})
      FOR JSON PATH)) AS modules,
    JSON_QUERY((SELECT t.name AS [table], c.name, TYPE_NAME(c.user_type_id) AS [type],
        c.max_length AS bytes, c.precision, c.scale
      FROM sys.tables t JOIN sys.columns c ON c.object_id = t.object_id
      WHERE t.schema_id = SCHEMA_ID(N'dbo') AND t.name IN ({sql_names(tables)})
      ORDER BY t.name, c.column_id FOR JSON PATH)) AS columns
FOR JSON PATH, WITHOUT_ARRAY_WRAPPER;
""")


def fixture_ddl(columns, *, table_names=TABLES, login_identity=False):
    tables = {table: [] for table in table_names}
    for column in columns:
        name, kind = column["name"], column["type"]
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise ValueError("An unexpected column identifier requires review.")
        if kind in ("nvarchar", "varchar", "varbinary", "binary"):
            size = column["bytes"]
            size = "max" if size == -1 else size // (2 if kind == "nvarchar" else 1)
            kind = f"{kind}({size})"
        elif kind == "decimal":
            kind = f"decimal({column['precision']},{column['scale']})"
        elif kind == "datetime2":
            kind = f"datetime2({column['scale']})"
        elif kind not in SCALAR_TYPES:
            raise ValueError("An unsupported synthetic column type requires review.")
        if login_identity and column["table"] == "UserLoginSessions" and name == "SessionId":
            if kind != "bigint":
                raise ValueError("Unexpected HIS session identity type.")
            tables[column["table"]].append(f"[{name}] bigint IDENTITY(90000,1) PRIMARY KEY")
        else:
            tables[column["table"]].append(f"[{name}] {kind} NULL")
    if not all(tables.values()):
        raise ValueError("The synthetic table projection is incomplete.")
    return "\n".join(f"CREATE TABLE dbo.[{table}] ({', '.join(fields)});" for table, fields in tables.items())


def validate_modules(modules, reviewed):
    definitions = {row["name"]: row["definition"] for row in modules}
    if len(modules) != len(reviewed) or definitions.keys() != reviewed.keys():
        raise ValueError("The reviewed SQL fixture module set changed.")
    for row in modules:
        computed = hashlib.sha256(row["definition"].encode("utf-16le")).hexdigest()
        if computed != reviewed[row["name"]] or computed != row["digest"].lower():
            raise ValueError(f"SQL fixture definition requires review: {row['name']}.")
    return definitions


@contextmanager
def disposable_database(ddl, modules, *, profile="read"):
    reviewed, _, supplemental = PROFILES[profile]
    read_only = profile not in ("cache", "login")
    if modules.keys() != reviewed.keys() or any(
        hashlib.sha256(definition.encode("utf-16le")).hexdigest() != reviewed[name]
        for name, definition in modules.items()
    ):
        raise ValueError("The SQL fixture module set must match its reviewed scope.")
    target = database_name(secrets.token_hex(8))
    identity = sql_json("master", f"""
SET NOCOUNT ON;
IF DB_ID(N'{target}') IS NOT NULL THROW 50001, 'Disposable catalog already exists.', 1;
GO
CREATE DATABASE [{target}];
GO
SET NOCOUNT ON;
SELECT DB_ID(N'{target}') AS id FOR JSON PATH, WITHOUT_ARRAY_WRAPPER;
""")["id"]
    try:
        seed = "\n".join(Path(__file__).with_name(name).read_text(encoding="utf-8")
                         for name in ("disposable_fixtures.sql", *supplemental))
        if profile == "login":
            seed = "SET IDENTITY_INSERT dbo.UserLoginSessions ON;\n" + seed + "\nSET IDENTITY_INSERT dbo.UserLoginSessions OFF;"
        definitions = "\nGO\n".join(modules[name] for name in reviewed)
        sqlcmd(target, f"SET NOCOUNT ON;\n{ddl}\nGO\n{definitions}\nGO\n{seed}")
        if read_only:
            sqlcmd("master", f"ALTER DATABASE [{target}] SET READ_ONLY;")
        state = sql_json("master", f"""
SET NOCOUNT ON;
SELECT is_read_only AS read_only FROM sys.databases
WHERE name = N'{target}' AND database_id = {int(identity)} FOR JSON PATH, WITHOUT_ARRAY_WRAPPER;
""")
        if state.get("read_only") is not read_only:
            raise RuntimeError("The created disposable SQL catalog does not have the expected access mode.")
        yield target
    finally:
        sqlcmd("master", f"""
SET NOCOUNT ON;
IF DB_ID(N'{target}') <> {int(identity)} OR DB_ID(N'{target}') IS NULL
    THROW 50002, 'Refusing to drop a catalog whose verified identity changed.', 1;
DROP DATABASE [{target}];
IF DB_ID(N'{target}') IS NOT NULL THROW 50003, 'Disposable catalog still exists.', 1;
""")


def synthetic_token(secret, hospital, user, session, *, expires_in=120):
    def segment(value):
        return base64.urlsafe_b64encode(value).rstrip(b"=")

    claims = {"iss": "his-smoke", "aud": "his-smoke", "exp": int(time.time()) + expires_in,
              "hospId": str(hospital), "userId": str(user), "sessionId": str(session), "jti": secrets.token_hex(12)}
    body = segment(b'{"alg":"HS256","typ":"JWT"}') + b"." + segment(json.dumps(claims).encode("utf-8"))
    signature = segment(hmac.new(secret.encode("utf-8"), body, hashlib.sha256).digest())
    return (body + b"." + signature).decode("ascii")


def message_fixture_returned(status, payload):
    if status != 200 or not isinstance(payload, dict) or payload.get("result") is not True:
        return False
    data = payload.get("data")
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
        return False
    item = items[0]
    return (item.get("id") == "66001" and item.get("conversationId") == "65001"
            and item.get("text") == "Synthetic membership check only.")


def chat_history_evidence(port, tokens):
    cases = (
        ("chat-history-first-member", "PRIMARY", 1101, 5101, True),
        ("chat-history-second-member", "CHAT_PEER", 1101, 5101, True),
        ("chat-history-same-branch-nonmember", "OTHER_STORE", 1101, 5104, False),
        ("chat-history-other-branch", "OTHER_BRANCH", 1101, 5101, False),
        ("chat-history-other-hospital", "OTHER_HOSPITAL", 1101, 5101, False),
    )
    rows = []
    for case_id, actor, branch, role, allowed in cases:
        path = f"/api/Chat/getChatMessages?branchId={branch}&roleId={role}&conversationId=65001&limit=1"
        status, payload = loopback_read(port, path, tokens[f"HIS_SANDBOX_TOKEN_{actor}"])
        returned = message_fixture_returned(status, payload)
        denied = (status in (403, 404) and isinstance(payload, dict)
                  and payload.get("result") is False and payload.get("data") is None)
        rows.append({"id": case_id, "status": status, "returned_synthetic_message": returned,
                     "passed": returned if allowed else denied})
    return rows


def session_evidence(port, secret):
    path = "/api/Chat/getChatCapabilities?branchId=1101&roleId=5101"
    status, payload = loopback_read(port, path, synthetic_token(secret, 9101, 7101, 8101))
    envelope = payload if isinstance(payload, dict) else {}
    data = envelope.get("data")
    active = (status == 200 and envelope.get("result") is True and isinstance(data, dict)
              and set(data) == {"canUseChat"} and data["canUseChat"] is True)
    rows = [{"id": "active-synthetic-session", "status": status, "passed": active}]
    for case_id, session_id, expiration in (("revoked-synthetic-session", 8105, 120),
                                            ("expired-synthetic-session", 8101, -60)):
        status, payload = None, None
        if active:
            token = synthetic_token(secret, 9101, 7101, session_id, expires_in=expiration)
            status, payload = loopback_read(port, path, token)
        rows.append({"id": case_id, "status": status, "passed": status == 401 and payload is None})
    return rows


def permission_evidence(port, secret):
    actors = {
        "HIS_SANDBOX_TOKEN_PRIMARY": (9101, 7101, 8101),
        "HIS_SANDBOX_TOKEN_OTHER_BRANCH": (9101, 7102, 8102),
        "HIS_SANDBOX_TOKEN_OTHER_STORE": (9101, 7104, 8104),
        "HIS_SANDBOX_TOKEN_OTHER_HOSPITAL": (9102, 7201, 8201),
        "HIS_SANDBOX_TOKEN_WITHOUT_CHAT": (9101, 7103, 8103),
        "HIS_SANDBOX_TOKEN_CHAT_PEER": (9101, 7105, 8106),
    }
    tokens = {actor: synthetic_token(secret, *identity) for actor, identity in actors.items()}
    file = Path(__file__).with_name("disposable_cases.json")
    cases = load_cases(json.loads(file.read_text(encoding="utf-8")), tokens)
    results = run_checks(cases, lambda path, token: loopback_read(port, path, token))
    history = chat_history_evidence(port, tokens)
    return results, history, session_evidence(port, secret)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("assembly", type=Path, help="Path to the local built HISWEBAPI.dll.")
    options = cli.parse_args()
    try:
        dotnet = shutil.which("dotnet")
        assembly = options.assembly.resolve(strict=True)
        if dotnet is None or assembly.name != "HISWEBAPI.dll":
            cli.error("Supply a local build and ensure dotnet is available.")
        catalog = read_catalog()
        modules = validate_modules(catalog["modules"], REVIEWED_MODULES)
        with disposable_database(fixture_ddl(catalog["columns"]), modules) as database:
            connection = (f"Data Source={SERVER};Initial Catalog={database};Integrated Security=True;"
                          "ApplicationIntent=ReadOnly;Connect Timeout=5;Pooling=False;Encrypt=True;TrustServerCertificate=True")
            with isolated_api(dotnet, assembly, connection_string=connection) as (base, secret):
                results, history, sessions = permission_evidence(int(base.rsplit(":", 1)[-1]), secret)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Disposable verification stopped: {exc}", file=sys.stderr)
        return 2
    passed = all(row["passed"] for row in results + history + sessions)
    print(json.dumps({
        "scope": "loopback API backed by a read-only disposable SQL catalog with synthetic rows",
        "assembly_sha256": hashlib.sha256(assembly.read_bytes()).hexdigest(),
        "read_only_modules": REVIEWED_MODULES,
        "disposable_catalog_removed": True,
        "read_cases": results, "chat_history_cases": history, "session_cases": sessions, "passed": passed,
    }, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
