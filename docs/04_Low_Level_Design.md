# Low-level design

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** Backend lead (role to be assigned).

## 1. Python modules

Python modules: api, orchestration, llm, retrieval, tools, adapters, policy, training, memory, audit, workers. Dependency direction: API → application services → interfaces → infrastructure adapters.

## 2. Interfaces

Interfaces: ModelGateway.generate(messages, schemas, budget); KnowledgeRetriever.search(query, scope, version); PolicyEngine.authorize(identity, action, resource); ToolExecutor.execute(tool_id, args, context); PlatformAdapter.invoke(operation_id, args, delegated_identity).

## 3. Agent graph

Agent graph: authenticate → classify → retrieve → plan → validate → read OR preview → wait_approval → reauthorize → execute → respond. Terminal states: completed, denied, cancelled, failed, unknown_outcome. Limit loops and persist checkpoints.

## 4. Use Pydantic strict schemas, async HTTP client, typed domain errors and dependency in

Use Pydantic strict schemas, async HTTP client, typed domain errors and dependency injection. Do not allow model-generated URLs, SQL or code execution. Map operation IDs to fixed endpoints.

## 5. For 

For .NET integration follow controller/repository/ICustomSqlHelper/stored procedure conventions where relevant; use existing HIS response envelope and DMS helper. Keep configuration scoped; use local secrets.

## 6. Acceptance

Acceptance: unit tests mock each interface; integration tests verify actual HIS contracts; cancellation and unknown outcomes cannot trigger duplicate writes.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
