# Dashboard reporting qualification

The existing HIS endpoint is `GET /api/Home/getDashBoardStates`. The controller takes `branchId` and `roleId`, gets the user ID from the native HIS session, and calls `S_DashBoard_States`. The repository returns the procedure’s columns as a dynamic response rather than projecting each value to an approved response type. [HIS controller](../../HisWebApi/Controllers/HomeController.cs#L271) · [HIS repository](../../HisWebApi/Repositories/Implementations/HomeRepository.cs#L545)

## Candidate counts

| HIS field | Candidate field | Observed meaning |
| --- | --- | --- |
| `totalVisitedCount` | `opd_appointments` | Noncancelled appointment rows in the branch for the SQL server’s current date. The HIS interface labels this card Visited Patients. The procedure counts appointment rows. |
| `totalAdmission` | `admissions` | Noncancelled patient visit rows in the branch with today’s admission date. |
| `totalDischarge` | `discharges` | Noncancelled patient visit rows in the branch with today’s discharge date. |

The observed procedure revision is pinned by SHA-256 in the disposable SQL verifier. The projection accepts exactly one successful result row and returns only the three nonnegative integer counts. Missing or malformed results fail validation. The finance and laboratory columns are outside the projection. [Dashboard interface](../../HIS_Frontend/src/screens/dashboard/types.ts) · [Projection](../../HIS_AI_Agent/his_ai/dashboard_reporting.py) · [SQL fixture](../phase-0/sandbox/dashboard_fixtures.sql)

## Access and release decision

The rehearsal verified the HTTP contract, session challenges, native role membership and exact counts in the authorized branch for each of two synthetic hospitals. The separate role checks denied another branch, another hospital and an unassigned role. The reporting endpoint received business data requests only in each verified fixture scope. [Rehearsal](../../HIS_AI_Agent/tests/dashboard_reporting_his_sandbox.py)

The observed procedure declares `@roleId` and omits it from the query filters. Branch membership alone establishes no department or measure-level reporting grant. A pilot needs a native authorization contract covering the approved counts, explicit product and privacy acceptance of their definitions, and passed scope tests on its deployed procedure. Until then, the assistant offers the authorized Dashboard screen for supported current-count requests. No reporting MCP tool is registered. [Phase 3 exit criteria](../phase-0/implementation-plan.md#phase-16-acceptance-criteria)

Run the rehearsal from `HIS_AI_Agent` with the usual local .NET and Python toolchain and the inspected `HISWEBAPI.dll`.

```powershell
uv run --locked python -m tests.dashboard_reporting_his_sandbox $hisAssembly
```

The test reads SQL metadata from the existing HIS catalog, creates a disposable fixture, pins the reviewed module definitions, and makes the fixture read-only before calling the local API. The verifier removes its own fixture afterward.
