# Performance, cost and capacity plan

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** Performance lead (role to be assigned).

## 1. Baseline

Baseline: measure p50/p95 first token and total latency, input/output tokens, tool calls, retrieval time, errors and concurrency. Benchmark local models using actual approved test cases.

## 2. Reduce tool schema tokens by permission filtering and top-k retrieval (start 3–5); ca

Reduce tool schema tokens by permission filtering and top-k retrieval (start 3–5); cap history and API payload; summarize older turns; cache only authorized versioned static knowledge. Never cache patient data across users.

## 3. Use deterministic routing for obvious intents, small model only when benchmarked, par

Use deterministic routing for obvious intents, small model only when benchmarked, parallel independent reads with bounded concurrency, streaming and connection pooling. Set per-run token/tool/time budgets and circuit breakers.

## 4. Example

Example: 500 schemas × 200 tokens = 100,000 vs 5 × 200 = 1,000; 99% reduction in schema tokens only, not total cost. Actual savings require measurement.

## 5. Capacity model

Capacity model: requests/sec × average service time ≈ concurrent work; benchmark model KV cache, context length and GPU/CPU RAM. Small 4 GB machines are experimental only; select hardware after load test.

## 6. Cost model

Cost model: input/output token rates × usage plus inference hardware, storage, monitoring and staffing. Local inference has infrastructure cost. Set budgets per tenant and alerts; no unverified price assumptions.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
