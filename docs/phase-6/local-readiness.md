# Local recovery and release readiness

The local rehearsal runs the gateway and agent on loopback with synthetic identities. It exercises capacity, catalog rollback, a consistent SQLite snapshot and recovery into a new directory. It verifies the restored system by restarting the services, reading the original receipt, rejecting the restored pending approval, and resolving a citation from the restored release. [Verification status](../../DEVELOPMENT_STATUS.md)

The workstation acceptance run used a fresh HIS API build and installed Chrome. All 22 agent checks passed. A separate SQL-backed regression reproduced two existing Stock Receiving scope failures, so the receipt operation remains outside the AI tool registry. [Workstation evidence](../../DEVELOPMENT_STATUS.md#workstation-acceptance-run)

The 4 December pilot-readiness retest passed all 23 agent checks, including 11 Staff Chat attachment cases against the existing HIS download endpoints, a read-only disposable database and a temporary DMS directory. The AI tool registry retains its existing single Staff Chat capability operation. [Pilot-readiness evidence](../../DEVELOPMENT_STATUS.md#pilot-readiness-retest) · [DMS check design](../phase-0/sandbox/README.md#staff-chat-attachment-verification)

The subsequent release-boundary run passed all 24 agent checks. The ASP.NET Core gateway listens only on its designated IPv4 loopback port. Both services reject pilot mode, and the test verified the default-disabled tool and approval routes. [Release boundary evidence](../../DEVELOPMENT_STATUS.md#pilot-release-boundary-verification)

The operational readiness run passed all 25 checks. It verified that a stopped agent or invalid catalog makes the gateway unready and that catalog rollback restores readiness and citations. The isolated HIS API check now covers 13 selected contracts and 24 authentication challenges, including Doctor, Lab, Home and Admin. [Pilot operational readiness results](../../DEVELOPMENT_STATUS.md#pilot-operational-readiness)

The standalone local demo is available for workstation walkthroughs. The full Phase 6 verifier now launches the same stack for Chrome training checks and verifies cited answers in English and Hinglish. [Launch the standalone demo](../../HIS_AI_Agent/README.md#try-the-local-demo) · [Demo verification](../../DEVELOPMENT_STATUS.md#standalone-local-demo)

The cache rehearsal run passed all 26 Phase 6 checks. Native logout invalidated the fixture bearer and its existing Staff Chat tool access. When the cache stopped, the SQL fallback preserved the expected decisions for a logged-out session and an active session. [Local pilot cache results](../../DEVELOPMENT_STATUS.md#local-pilot-cache-rehearsal)

The durable revocation rerun passed all 26 Phase 6 checks. It verified that native logout persists to SQL, invalidates the refresh token, and closes a Staff Chat connection that was already open. The same bearer remained denied after the cache stopped. [Durable revocation results](../../DEVELOPMENT_STATUS.md#durable-staff-chat-revocation-rehearsal)

## Reproduce the recovery drill

Use a current, dedicated synthetic AI database and an active reviewed catalog. Run from `HIS_AI_Agent`. Both output directories must be new. The backup publishes `manifest.json` after validation. The restore publishes `restore.json` after the integrity checks, catalog validation and expiration of pending approvals. Use the restored output for rehearsal after that marker exists.

```powershell
$env:AI_ENVIRONMENT = 'synthetic'
uv run --locked python -m his_ai.recovery --output $backup backup --database $aiDatabase --catalog $knowledgeCatalog
uv run --locked python -m his_ai.recovery --output $restored restore $backup
```

The backup contains the AI SQLite snapshot and the active catalog revision. It leaves the source database and archive unchanged. Approval receipts are preserved, pending approvals expire with an audit record, and recovery executes no approval. SHA-256 checks detect accidental corruption in the local files. Production backup encryption, off-host storage, retention and recovery objectives need operations approval and a rehearsal in the target environment. [Disaster recovery design](../20_Disaster_Recovery.md)

Use the gateway `/health/ready` probe during the drill. It follows agent storage and catalog readiness while `/health/live` remains available for triage. After restoring the catalog, verify that a synthetic answer cites the restored release digest. [Local readiness triage](../21_Operations_Runbook.md#local-synthetic-gateway)

## Run the assembled workstation stack

The workstation launcher starts the existing HIS React frontend and ASP.NET Core API alongside the separate AI workspace. It replaces the frontend's usual API URL with the loopback API and starts the frontend without its regular Vite proxies. The interactive host uses an isolated configuration, an in-process cache, and a generated read-only catalog with synthetic branding and branches. The launcher verifies the landing page, scoped API access, and the AI browser suite before printing the URLs. [Launcher and verification commands](../../HIS_AI_Agent/README.md#start-the-full-workstation-rehearsal)

The full local verification also runs a writable disposable login fixture. The HIS sign-in form submits a temporary account, and the guide accepts the native token that the existing HIS login issues. The verifier checks a rejected password, a cited guide answer, revocation after logout and the stored session timestamps. The browser calls the guide through the HIS frontend origin. The pilot still requires validation of native sign-in and the complete role and Staff Chat navigation workflow on the designated deployment. [Pilot handoff](pilot-handoff.md#pilot-entry-and-acceptance)

## Pilot release gates

The confirmed local release baseline is `HIS_Frontend` at `2675cfb` and `HisWebApi` at `cc5d1e3`. The user confirmed `GWT_HIS_API` is the existing HIS database. The workstation runs use generated data in disposable SQL fixture catalogs. The pilot requires a separate approved nonproduction deployment and synthetic test accounts and records. [Proposed pilot scope and approvals](../phase-0/pilot-review.md)

The release handoff links the verified clean source archive and records the evidence and accountable role for each remaining gate. [Pilot release handoff](pilot-handoff.md)

- Record approval of the pilot release and verify HIS permissions and revocation against the pilot fixtures, including effective scope on the approved read contract.
- Record module-owner approval of the knowledge guides and the independent bilingual evaluation.
- Complete the staff training rehearsal with the training owner and accessibility participants.
- Keep business writes disabled until a named workflow has its verified contract, idempotency and reconciliation evidence, and separate security and business approval.
- Verify the deployed runtime lifecycle, broader HIS regression, representative capacity, support handover and approved recovery objectives. The legacy HIS assembly remains on its existing target and requires the platform owner’s lifecycle disposition. [.NET support policy](https://dotnet.microsoft.com/en-us/platform/support/policy/dotnet-core)

The local workload measures scoped gateway reads and recovery into fresh loopback processes. It has no representative pilot traffic, production dependencies or deployed runtime approvals. [Operations runbook](../21_Operations_Runbook.md)

## Local cache and revocation rehearsal

The role-withdrawal check temporarily deactivates a single synthetic role mapping. It verifies the native HIS denial, checks that an issued MCP credential returns no capability data, restores the fixture role, and verifies a fresh credential. The original MCP credential remains withdrawn.

The optional Phase 6 cache check runs the existing HIS API against a disposable synthetic SQL catalog and Microsoft Garnet on an ephemeral loopback port. It verifies the native logout request, persisted session and refresh-token revocation, the cache entry's time-to-live, withdrawal of the previously bound Staff Chat tool and fallback when the cache stops. It opens a Staff Chat connection in Chromium through a normal HIS socket ticket and waits for `ChatAccessRevoked` and connection closure after logout. The gateway exposes only the fixture Staff Chat capability read and keeps its approval routes disabled. [Garnet release used in the rehearsal](https://github.com/microsoft/garnet/releases/tag/v2.2.8)

Run from `HIS_AI_Agent` with the normal Phase 6 toolchain and a local HIS assembly. The cache executable must be the local `garnet-server` tool installed from NuGet. The example assumes Windows.

```powershell
$cacheTools = Join-Path ([IO.Path]::GetTempPath()) 'his-ai-garnet-2.2.8'
dotnet tool install garnet-server --version 2.2.8 --tool-path $cacheTools --source https://api.nuget.org/v3/index.json
uv run --locked python scripts/verify_phase1.py --phase 6 `
  --his-assembly ../HisWebApi/bin/Debug/net8.0/HISWEBAPI.dll `
  --garnet (Join-Path $cacheTools 'garnet-server.exe')
```

Only the generated session fixture is writable during this check. When the cache stops, the same bearer that logged out must still be rejected, and a separate active session must remain usable. Set `AI_TRAINING_BROWSER_CHANNEL=chrome` to use installed Chrome or use the Playwright Chromium installed for the training suite. A pilot rollout requires repeating these checks against the deployment's identity, Redis and SQL configuration. [Fixture configuration](../phase-0/sandbox/README.md#staff-chat-cache-rehearsal)
