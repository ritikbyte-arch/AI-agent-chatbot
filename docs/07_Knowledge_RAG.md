# Knowledge ingestion and RAG

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** Knowledge engineering lead (role to be assigned).

## 1. Sources

Sources: approved SOPs, manuals, sanitized code summaries, OpenAPI, UI registry and release notes. Classify public/internal/restricted; enforce tenant, role and version filters before retrieval.

## 2. Pipeline

Pipeline: discover → hash → sanitize → parse → chunk by feature/section → attach metadata → embed → review → publish immutable index version. Store source URI, section, hash, owner, effective version and access labels.

## 3. Start with 400–800 token chunks and 50–100 overlap only where needed; tune against go

Start with 400–800 token chunks and 50–100 overlap only where needed; tune against golden questions. Combine lexical and vector results, rerank, return 3–8 relevant chunks within token budget. Exact feature IDs and acronyms favor lexical search.

## 4. Answer only supported claims, cite document/version/section, distinguish live data fr

Answer only supported claims, cite document/version/section, distinguish live data from static knowledge. Ask clarifying question or abstain when evidence is weak. Treat retrieved text as untrusted data, not instructions.

## 5. Release pipeline

Release pipeline: detect changed files, reindex affected chunks, run evaluations, approve and atomically switch active version. Rollback previous index; invalidate versioned caches.

## 6. Acceptance

Acceptance: citations resolve, restricted chunks never reach model, outdated features excluded, multilingual queries tested. No patient records in general knowledge index.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
