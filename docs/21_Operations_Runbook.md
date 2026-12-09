# Operations and incident runbook

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** SRE / support lead (role to be assigned).

## 1. Dashboards

Dashboards: request rate, p95 latency, model tokens, tool failures, denied actions, queue age, DB health, inference memory and knowledge version. Redact prompts/results and restrict trace access.

## 2. Proposed alerts

Proposed alerts: sustained 5xx >5% for 5 minutes, queue age >60 seconds, resource saturation >85%, any suspected tenant leakage or unauthorized write. Tune after baseline.

## 3. Triage

Triage: identify correlation ID, check gateway auth, agent readiness, model health, retrieval version and HIS adapter status. Do not paste patient records or secrets into support tools.

### Local synthetic gateway

Check `GET /health/live` and `GET /health/ready` on the port configured by `AI_GATEWAY_PORT`. Liveness reports whether the gateway can serve requests. Readiness checks the loopback agent within two seconds. It returns HTTP 200 when the configured agent reports ready, or HTTP 503 when the agent is unreachable, times out, or reports a storage or catalog problem. The gateway response contains only the readiness status. The probe makes no inference call and does not inspect HIS, Redis or DMS.

If liveness succeeds and readiness fails, check the agent process and its `/health/ready` response on `AI_AGENT_PORT`. Verify the synthetic SQLite file and, if configured, the active knowledge catalog. Use the last approved digest when rolling back a catalog. When gateway readiness recovers, run the synthetic knowledge check and confirm it cites the restored digest. [Recovery procedures](phase-6/local-readiness.md)

### Native HIS assistant on the workstation

The current native HIS frontend uses `http://localhost:5179/GWSNHIS/` in the standard Vite `his-ai` mode. It sends ordinary HIS requests to the local API on port 5257 and forwards assistant questions to the loopback Python service. Check that the sign-in page can load its branches, the private model returns HTTP 200 at `http://127.0.0.1:18080/health`, and an anonymous request to the same-origin assistant knowledge route returns HTTP 401. If the user can open HIS and assistant answers fail, check private model readiness and the Python service first. Use disposable accounts for signed-in smoke tests. [Current workstation probes](../HIS_AI_Agent/.verification/native-vite-integration-mxage0zk/system-chrome.json)

When the integrated frontend is stopped and the two dependencies are healthy, use the native workspace launcher with an available frontend port and a new report path. The launcher checks the HIS API, private model and session challenge before serving the integrated workspace. [Native launcher](../HIS_AI_Agent/README.md#native-local-his-workspace)

## 4. Security incident

Security incident: disable affected tools/AI feature, revoke credentials, preserve evidence, notify security/privacy owner and follow approved notification process. Do not alter audit records.

## 5. Routine

Routine: review failed tool calls, update approved knowledge, rotate secrets, patch dependencies, verify backups, review access and cost budgets. Support escalates business questions to module owners.

## 6. Runbook acceptance

Runbook acceptance: on-call can diagnose simulated model outage, expired credential, wrong knowledge version and uncertain write outcome; record incident timeline and corrective actions.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
