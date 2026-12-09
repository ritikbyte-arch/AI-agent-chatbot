# Local HIS API verification

The local check starts the built HIS assembly using a fresh temporary profile, a generated test signing key, and an ephemeral `127.0.0.1` port. SQL and Redis connection settings are empty, external routes are unavailable to the checker, and the child process exits after verification. The checker reads Swagger and makes anonymous and invalid-bearer GET requests. The two mutation routes in scope are inspected through Swagger metadata only.

## Executed evidence

- Swagger returned HTTP 200. The local build exposed all nine selected HTTP method/path pairs. Swagger omitted the operation IDs and response schemas for those endpoints. It described JSON for GRN save and multipart form data for patient create/update. [Runtime evidence](local-report.json)
- Seven HTTP routes and the Staff Chat hub each returned **401** for both anonymous and invalid-bearer requests. These 16 checks establish authentication at those local entry points. [Runtime evidence](local-report.json)
- Three verifier tests passed. They cover isolation from inherited configuration, omission of undocumented fields and detection of a missing method. [Tests](test_verify.py)
- The read-only catalog check found all **25 selected stored procedures and functions** in the user-specified local `GWT_HIS_API`. It records parameter names and types plus definition hashes, including the patient reads whose definitions are missing from the source checkout. This confirms the local object signatures. [Catalog query](catalog.sql) · [Catalog report](catalog-report.json)
- A separate read of the `S_GetStockReceivingList` declaration from `sys.sql_modules` confirmed `@storeType nvarchar(50) = NULL`. The repository omits it. [Stock Receiving module](../modules/pharmacy-stock-receiving.md)

To reproduce from the workspace root, build the checked-out API and pass its compiled assembly to the checker.

```powershell
dotnet build HisWebApi/HISWEBAPI.csproj --no-restore --nologo
python -B HIS_AI_Docs/phase-0/sandbox/verify.py HisWebApi/bin/Debug/net8.0/HISWEBAPI.dll
```

The checker now also includes protected Doctor department, Lab sample type, Home company settings and Admin role list routes. The Phase 6 verifier runs this check when supplied with the HIS assembly. These requests verify published route metadata and the authentication challenge with SQL and Redis disabled. [Pilot verification status](../../../DEVELOPMENT_STATUS.md)

## Remaining local sandbox evidence

Effective role and record permissions need confirmed synthetic test users and records. Use the module-specific fixtures in the [pilot records](../README.md#deliverables). Exercise each allowed case through its normal login and API path, then verify wrong role, branch, hospital and object denials. Verify logout, grant revocation, file authorization and active Chat connections with the deployed cache and DMS configuration. Record identity and release metadata without storing tokens, credentials or patient data. The catalog query used local shared memory and system views. It did not execute HIS procedures or read business rows.

### Staff Chat cache rehearsal

The cache fixture imports the hash-pinned mail and SMS configuration procedures and the HIS session and Chat socket ticket procedures. Generated configuration values let the existing User controller initialize and point both providers to loopback. No notification service is started. The built HIS API runs the native logout against writable synthetic rows in a newly created disposable catalog with a fresh loopback Garnet process. The standard permissions and attachment fixtures remain read-only. Reports contain test outcomes and cache TTL, with no tokens or configuration values from the existing HIS database. [Cache fixture rows](cache_fixtures.sql) · [Rehearsal command](../../phase-6/local-readiness.md#local-cache-and-revocation-rehearsal)

| Pilot | Synthetic fixtures needed | Acceptance evidence |
| --- | --- | --- |
| Pharmacy Stock Receiving | An authorized operator and a restricted operator, with receipts in allowed and disallowed stores and branches | The eligible receipt can be read through the HIS API. An out-of-scope receipt or branch is denied under a valid session. Verify the allowed response projection. |
| Staff Chat | Active and revoked sessions, two participants, and a third user outside the conversation | Capability and message checks respect branch, role and participation. Revocation takes effect on HTTP calls and active connections. |
| Patient Registration | Synthetic records with overlapping local identifiers in separate scopes and the applicable test roles | Authorized lookup succeeds in its scope. Cross-scope search, details and document access reveal no record. Registration remains guidance-only for AI pending privacy and permission review. |

### Authenticated synthetic read verifier

The [permission verifier](verify_permissions.py) checks the known Stock Receiving detail and Staff Chat capability GET routes on `127.0.0.1`. Use the [fixture manifest](permission-fixtures.example.json) as a template. Its environment is unconfirmed and the identifiers are placeholders. Set the environment to `synthetic-local` only after confirming the API target, accounts and records. Supply short-lived test bearer tokens through the named `HIS_SANDBOX_TOKEN_*` environment variables. The verifier uses existing authenticated sessions and does not sign in users itself.

```powershell
python -B HIS_AI_Docs/phase-0/sandbox/verify_permissions.py <confirmed-fixture-manifest> --port <synthetic-api-port>
```

Each denial needs two passing controls. The restricted actor must already have demonstrated a valid, permitted read. A distinct authorized actor must successfully access the same target and input. An HTTP 401, a failed control, or a denial that includes response data fails the check. An explicit Staff Chat capability of `false` can count as a denial. The report contains case IDs, status, operation, expected outcome and result codes. Tokens, query identifiers and response bodies stay out of the report. Session revocation, Staff Chat participation, Patient Registration and DMS require separate verified fixtures.

The verifier passed nine tests using fake responses and an ephemeral loopback test handler. No authenticated requests were sent to HIS for this verification. [Tests](test_verify_permissions.py)

### Disposable SQL-backed verification

The [disposable runner](disposable_sql.py) reads column metadata and eleven reviewed read-only module definitions from the user-specified local catalog. It checks their hashes, creates an empty temporary catalog, inserts [synthetic fixtures](disposable_fixtures.sql), and makes the catalog read-only before starting the loopback HIS build. Test bearer tokens use the temporary server's signing key and exercise its real JWT middleware. The runner stops the server and removes its own catalog after the checks. Existing catalogs supply metadata only.

| Evidence | Result |
| --- | --- |
| Pharmacy Stock Receiving details | All five allowed controls returned their synthetic receipts. The other-hospital case was denied. Two same-hospital cases returned the requested synthetic receipt despite the fixture's branch or store restriction. |
| Staff Chat capabilities | All eight checks passed. A same-branch operator could use Staff Chat with their assigned role and received HTTP 403 when requesting a different role. Other-branch, other-hospital and missing-right denials also passed. |
| Staff Chat history | Both participants retrieved the synthetic message. The same-branch nonmember received HTTP 404. Other-branch and other-hospital requests received HTTP 403. The three denials returned no message data. |
| Session revocation and expiry | The active control returned HTTP 200 with `canUseChat: true`. Both a token for a logged-out session and an expired token for the active session returned HTTP 401 without a response body. The revocation check uses the local session-store fallback. |
| Cleanup | The temporary catalog was removed. A separate local catalog check found no remaining `HIS_AI_P0_` catalogs. |

22 of 24 checks passed. Keep the Stock Receiving detail operation out of the tool registry until the HIS owner confirms the intended branch/store policy and the denied cases pass. The fixture uses a column projection without production constraints and keeps message text out of the report. The login endpoint, deployed Redis revocation behavior, active SignalR connections and Patient Registration record access remain outside these checks. The local Staff Chat DMS supplement runs separately. [Redacted SQL-backed report](disposable-report.json) · [Synthetic case matrix](disposable_cases.json)

From the workspace root with the checked-out build and local SQL Express access, run `python -B HIS_AI_Docs/phase-0/sandbox/disposable_sql.py HisWebApi/bin/Debug/net8.0/HISWEBAPI.dll`. The runner exits with `1` for a completed run with failed scope cases and `2` for a setup error. Review any SQL definition drift before updating the pinned hashes.

### Staff Chat attachment verification

The DMS supplement pins the reviewed `S_GetChatAttachment` definition, extends the disposable catalog with synthetic attachment rows, and creates the matching file inside the loopback host's temporary DMS root. It verifies the authorized byte and header response, denies mismatched scope and missing files, and checks anonymous and revoked sessions. The report excludes attachment content, tokens and file paths. The Phase 6 verifier runs it when supplied `--his-assembly`. The deployed DMS root and attachment uploads are outside this check. [Verifier](staff_chat_dms.py) · [Attachment rows](dms_fixtures.sql)

```powershell
python -B HIS_AI_Docs/phase-0/sandbox/staff_chat_dms.py HisWebApi/bin/Debug/net8.0/HISWEBAPI.dll
```

### Native login and navigation fixture

The native browser check imports hash-pinned HIS login, role, rights, menu and Staff Chat definitions into a new disposable catalog. It uses one hospital's rights catalog because the legacy `S_GetUSerAccessRights` procedure pivots on right names. The two-hospital guide test runs separately and checks both authorized citations and cross-hospital denial. [Navigation fixture](navigation_fixtures.sql) · [Local launcher](../../HIS_AI_Agent/README.md#start-the-full-workstation-rehearsal)
