# Identity and permission mappings

**Evidence status** | Checked-out source and SQL references · Effective sandbox grants pending

| Layer | Observed authority | Implication for the AI integration |
| --- | --- | --- |
| Session and tenant | HIS validates signed JWT issuer, audience, expiry and revocation. `GetGlobalValues` reads `hospId` and user information from the validated principal. Staff Chat also requires a session ID. | Gateway derives identity from the validated HIS session. Branch and role selections remain untrusted until checked against current grants. Model, frontend storage and request body carry no authority. |
| Navigation | `User/getUserTabAndSubMenuMapping` receives branch and role, uses JWT user ID, and calls `S_UserTabAndSubMenuMapping` on cache miss. The frontend builds dynamic routes from its returned page list. | The page list is navigation evidence. The source `hasAccess` helper currently returns `true`. Persisted UI state is unsuitable for live tool decisions. |
| Legacy rights | `User/getUserAccessRights` reaches `S_GetUSerAccessRights`; the mapping is consumed by UI features. Role and user menu mappings have separate administration paths. | Review exact right names and grants per operation with the platform owner. Derive a separate tool eligibility decision from authoritative HIS policy. |
| Record and action scope | Controllers often declare `[Authorize]` and pass context into repositories. The traced modules vary by endpoint in hospital, branch, role, actor and record arguments. | Require an operation record with the precise source of authorization, object and scope checks, request/response schemas, release, fixtures and effective expiry. Deny if any part is unavailable. |
| Chat | Chat uses `CanUseStaffChat`, `CanUseCrossDepartmentStaffChat`, branch/role/peer rules, membership and a separate admin mapping in checked-in SQL. | Model training guidance and any proposed capability lookup remain separate from chat content and management rights. |

[JWT validation](../../HisWebApi/Configuration/JwtConfigurationExtensions.cs) · [Global values](../../HisWebApi/Configuration/GlobalFunctions.cs#L16) · [User controller](../../HisWebApi/Controllers/UserController.cs#L402) · [User repository](../../HisWebApi/Repositories/Implementations/UserRepository.cs#L1382) · [Navigation store](../../HIS_Frontend/src/store/useAuthorizedPages.ts) · [Frontend route helper](../../HIS_Frontend/src/screens/navbar/components/accessControl.ts)

## Revocation dependency

The legacy API stores revocation markers in distributed cache, uses SQL session state in some fallback paths, and can treat a healthy shared-cache miss as active. The checked-in Home cache-clear implementation deletes all keys enumerated in its configured cache. If these paths share a cache, revocation state may be affected. If both revocation sources are unavailable, legacy fallback can treat the token as active. These are source observations. Deployed cache topology, endpoint policy, host settings and actual session behavior require owner review and authorized sandbox verification. The AI gateway requires a fresh active-session decision and must fail closed when it cannot establish one. AI must have no access to the HIS cache-clear operation or Redis security state. [Token revocation](../../HisWebApi/Services/Implementations/TokenRevocationService.cs#L44) · [Home cache operation](../../HisWebApi/Repositories/Implementations/HomeRepository.cs#L51)

## Permission evidence required before an operation can be enabled

Record the HIS release and owner, exact allow/deny rule, user-role-branch-hospital constraints, object scope, delegation audience and lifetime, approved field projection, audit identifiers and cooldown/revocation policy. Attach passing sandbox test IDs for permitted role, missing right, wrong hospital, wrong branch, wrong role, unauthorized object, revoked/expired session, policy outage and grant change. Partner with DBA for sanitized effective definitions and grants. Configure a disabled default for unmapped permissions, missing scope, omitted policy responses or unknown operations. Obtain module and security signatures before use.
