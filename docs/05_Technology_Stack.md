# Technology decisions and ADRs

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** Architecture owner (role to be assigned).

## 1. ADR-01

ADR-01: Python + FastAPI for AI service; C#/.NET remains HIS business layer; React/TypeScript remains UI. Python selected for ecosystem, not assumed speed advantage.

## 2. ADR-02

ADR-02: LangGraph for bounded stateful orchestration; plain deterministic functions for simple workflows. Avoid multi-agent complexity until benchmarked.

## 3. ADR-03

ADR-03: PostgreSQL + pgvector and full-text search for knowledge and AI state; evaluate BGE-M3 multilingual embeddings and reranking. Use separate AI database.

## 4. ADR-04

ADR-04: Ollama for local development; benchmark vLLM for dedicated GPU deployment. Provider interface permits approved alternatives; default no external patient-data transfer. Verify model licenses, tool support and hardware before selection.

## 5. ADR-05

ADR-05: official MCP SDK with authenticated private transport; internal typed calls are acceptable where MCP adds no value. React guided tours use stable feature IDs and allowlisted actions.

## 6. ADR-06

ADR-06: Docker Compose for pilot; worker queue only when needed; Redis isolated from HIS; OpenTelemetry and self-hosted observability with redaction. Temporal/Kubernetes deferred until justified.

## 7. Pin supported versions and lock dependencies after compatibility spike

Pin supported versions and lock dependencies after compatibility spike. Review .NET 8 support lifecycle and upgrade path with platform owner. Record alternatives, costs, owner and approval for each ADR.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
