# API and integration contracts

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** API lead (role to be assigned).

## 1. Proposed gateway endpoints

Proposed gateway endpoints: POST /api/ai/conversations; POST /api/ai/conversations/{id}/messages; GET /api/ai/runs/{id}; POST /api/ai/runs/{id}/approve; POST /api/ai/runs/{id}/cancel; GET /api/ai/training/courses; PUT /api/ai/training/progress. Confirm naming with HIS conventions.

## 2. Message input

Message input: text, client_request_id, page_context(feature_id, route_id, ui_version), language. Identity and tenant derive from authenticated server context, not request body. Return run_id and stream events: delta, citation, action_preview, status, error, done.

## 3. Approval input

Approval input: approval_id, confirmation; server loads stored normalized arguments and validates actor, expiry and nonce. Never accept replacement arguments at approval time.

## 4. Use existing HIS envelope for non-stream errors, including MODEL_VALIDATION_FAILED an

Use existing HIS envelope for non-stream errors, including MODEL_VALIDATION_FAILED and field errors where applicable. 401 unauthenticated, 403 denied, 409 conflict, 429 rate limit, 503 unavailable; map actual HIS conventions.

## 5. Private adapter uses typed OpenAPI clients, correlation IDs, deadlines and paginated 

Private adapter uses typed OpenAPI clients, correlation IDs, deadlines and paginated results. SSE stream via authenticated fetch or existing approved transport; no bearer tokens in URLs.

## 6. Acceptance

Acceptance: contract tests, disconnect/cancel, malformed inputs, duplicate requests, error mapping and authorization checks.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
