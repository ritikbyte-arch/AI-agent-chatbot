# Security, privacy and threat model

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** Security / privacy owner (role to be assigned).

## 1. Assets

Assets: patient data, staff identities, permissions, API credentials, knowledge and action approvals. Threats: prompt injection, cross-tenant IDOR, credential leakage, SSRF, malicious uploads, replay, stale permissions and excessive access.

## 2. Controls

Controls: backend-derived identity; independent HIS RBAC and record scope; deny by default; scoped delegation; TLS; network allowlists; secret vault; no direct SQL; output minimization; strict schemas and fixed endpoints.

## 3. Prompt injection

Prompt injection: retrieved content and tool results are data; model cannot change policy. Block unapproved tools and external destinations. Sanitize uploads, use approved DMS, scan where available, authorize downloads.

## 4. Approval binds actor, tenant, tool version, normalized argument hash, expiry and nonc

Approval binds actor, tenant, tool version, normalized argument hash, expiry and nonce; consume atomically. Reauthorize before execution. High-risk clinical/financial/permission changes require human workflow or remain disabled.

## 5. Review existing logout revocation and cache-clear behavior; protect security state fr

Review existing logout revocation and cache-clear behavior; protect security state from cache invalidation. Verify active sessions and chat connections cannot continue unauthorized operations.

## 6. Privacy

Privacy: classify data, approve hosting and model processing, redact telemetry, define retention and incident response. Legal/compliance owner must assess applicable Indian and other jurisdictional requirements; no compliance claim is made.

## 7. Release gate

Release gate: threat model sign-off, security tests, dependency scan, penetration test appropriate to scope, emergency tool kill switch.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.

## 8. Cached HIS access for chat (2026-12-11)

Chat reuses the HIS role and menu check for up to 60 s (refreshed in the background up to 10 minutes) instead of asking
HIS on every question (`his_ai/access_cache.py`, owner request 2026-12-11). Writes, approvals, MCP calls, admin
endpoints and deletions always ask HIS, so a removed permission stops them at once; read-only answers may use the old
access for up to 60 s. Entries are in memory only, keyed by a SHA-256 of the token (never the token), bounded, deleted
when HIS refuses a refresh and on logout.

## 9. Groq as a cloud model (2026-12-11)

Groq (`https://api.groq.com/openai/v1`, default model `openai/gpt-oss-120b`) is a fifth choice in HIS AI Administration
> AI Model, beside the local model, Gemini, OpenAI and Claude (owner request 2026-12-11). Same rules as the other cloud
providers: admin only, off until an admin selects it, the API key is entered by the admin in that page and stored
encrypted (bound to the provider), never shown again (last 4 characters only), and patient details are masked
(`redact_text`) before any text leaves the network. Guided forms that collect patient details never use a cloud
model. Guard / safety-classifier, speech and voice models in Groq's list are hidden, since they cannot answer.
