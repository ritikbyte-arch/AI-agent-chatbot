# Staff Chat capability read tool

The user delegated local technical approval on 3 December 2026. Phase 3 enables only the Staff Chat capability read in a disposable, synthetic HIS sandbox. The gateway rejects deployment settings outside its synthetic mode. Named owner approval, effective grants and revocation evidence on the deployed HIS release remain prerequisites for pilot use. [Pilot scope](../phase-0/pilot-review.md) · [Development status](../../DEVELOPMENT_STATUS.md)

| Registry field | Verified scope |
| --- | --- |
| Tool and version | `staff_chat_capability`, version 1. Read-only, idempotent capability check. |
| HIS operation | `GET /api/Chat/getChatCapabilities`. The tested Swagger contains both integer query parameters and omits an operation ID and response schema. The controller, DTO and runtime responses establish the contract. |
| Input | Exactly `branchId` and `roleId` as positive 32-bit integers. They must equal the scope approved when the tool credential was issued. The user, hospital and session come from the native HIS credential. |
| Authorization | HIS evaluates its active session, role, branch, hospital and Staff Chat rights through `S_ChatResolveScope`. Each tool listing and call rechecks the same native policy. A definitive HIS denial invalidates the presented MCP credential, and denials return no capability data. |
| Response | The success envelope is validated and projected to `{ "canUseChat": true }`. A missing right or invalid scope returns a tool error, and changes to the expected response shape fail closed. |
| Pagination and object access | A single capability value has no pages or object identifiers. The MCP registry returns one eligible tool and rejects an unexpected cursor. Conversations, messages, files and Stock Receiving are outside the registry. |
| Timeout, retry and audit | Two-second total upstream budget with one bounded retry on HTTP 502, 503 or 504. Disconnects cancel the upstream request. Gateway audit events record the synthetic identity and scope, operation version, correlation and outcome. |
| Activation and approval | Default off. The local flag enables the named loopback fixture only. External integration awaits the deployed contract and accountable approval. Business write tools remain disabled. |

A tool call that observes a revoked HIS session or a denied scope returns the corresponding tool error. A tool list that observes the denial returns an empty list. Both retire the presented MCP credential. Further requests using it receive `401 TOOL_SESSION_REQUIRED`, even after access is restored. An allowed response also checks that its credential is still current after the upstream read. Transient upstream failures use the existing retry and timeout behavior.

The gateway validates a native sandbox HIS bearer at `/api/ai/tool-sessions`, then calls HIS before issuing an opaque MCP credential lasting up to 25 seconds. The separate MCP credential cannot be used as a HIS bearer. The gateway retains the original credential in memory within the scoped grant, removes expired grants and forwards it only to the fixed HIS read path. The Python service and model never receive either credential. The tool is available to MCP clients through the isolated gateway. The existing chat and knowledge paths continue to use their own delegation and fixtures. [Controller](../../HisWebApi/Controllers/ChatController.cs#L18) · [DTO](../../HisWebApi/DTO/ChatDTO.cs#L73) · [Repository](../../HisWebApi/Repositories/Implementations/ChatRepository.cs#L135) · [MCP tool handlers](https://github.com/modelcontextprotocol/csharp-sdk/blob/main/docs/concepts/tools/tools.md)

Run the full portable verification and local SQL-backed read test from `HIS_AI_Agent`. The fixture runner uses metadata from the previously authorized local catalog, validates the reviewed SQL definition hashes, and seeds a newly created disposable catalog with synthetic rows. It marks the catalog read-only before API startup and removes it after shutdown. The gateway code has no SQL connection. [Disposable fixture](../phase-0/sandbox/README.md#disposable-sql-backed-verification)

```powershell
python scripts/verify_phase1.py --phase 3 --his-assembly ../HisWebApi/bin/Debug/net8.0/HISWEBAPI.dll
```

## HIS Staff Chat guide

The synthetic workstation launcher enables a feature-flagged panel on the existing HIS Staff Chat route. The frontend sends `branchId`, `roleId`, `text` and `language` to its same-origin proxy. The gateway accepts only the configured loopback frontend origin for browser requests and verifies the native fixture bearer. It calls the existing HIS capability endpoint before each answer and checks the exact boolean response. Only the configured fixture hospitals map to their matching guide tenant.

The gateway supplies the fixed Staff Chat page context and a short-lived credential scoped to the private Python guide endpoint. That credential cannot open AI conversations or access training. The agent returns matching guide text and citations from the synthetic catalog. It does not invoke the model or persist question text for this route. Staff messages, attachments, patient data and business operations are outside this integration. The normal gateway startup leaves the native guide route disabled, and enabling it in the rehearsal does not enable MCP or approvals. [Run the integrated local test](../../HIS_AI_Agent/README.md#start-the-full-workstation-rehearsal)
