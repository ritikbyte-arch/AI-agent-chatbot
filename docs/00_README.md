# Enterprise HIS AI Platform — documentation pack

Version 0.1 | 1 December 2026 | Draft for engineering review

The source review for this workspace is recorded in [Phase 0 discovery](phase-0/README.md). See [Development status](../DEVELOPMENT_STATUS.md) for the current gate and verification results.

Repository-ready Markdown documents. Start with business requirements, architecture and security. Use the Codex prompt after discovery. The design pack proposes preserving the existing React/.NET/SQL Server HIS and adding an independent Python AI service. The original draft preceded source verification. Current evidence and test results are tracked in the Phase 0 and status links above.

## Document index

- [Business requirements](01_Business_Requirements.md)
- [Software requirements specification](02_Software_Requirements.md)
- [System architecture and HLD](03_System_Architecture.md)
- [Low-level design](04_Low_Level_Design.md)
- [Technology decisions and ADRs](05_Technology_Stack.md)
- [Platform discovery and feature inventory](06_Platform_Discovery.md)
- [Knowledge ingestion and RAG](07_Knowledge_RAG.md)
- [MCP and tool registry specification](08_MCP_Tool_Specification.md)
- [AI memory and retention](09_Memory_Design.md)
- [Security, privacy and threat model](10_Security_Architecture.md)
- [AI database design](11_Database_Design.md)
- [Interactive training engine](12_Training_Engine.md)
- [API and integration contracts](13_API_Contracts.md)
- [Prompt and model behavior specification](14_Prompt_Engineering.md)
- [Performance, cost and capacity plan](15_Optimization.md)
- [Test-driven development plan](16_TDD_Test_Plan.md)
- [AI quality and evaluation plan](17_AI_Evaluation.md)
- [Deployment and environment guide](18_Deployment_Guide.md)
- [Implementation roadmap and milestones](19_Implementation_Roadmap.md)
- [Disaster recovery and continuity](20_Disaster_Recovery.md)
- [Operations and incident runbook](21_Operations_Runbook.md)
- [Codex implementation instructions](22_Codex_Implementation_Prompt.md)
- [Gap analysis and code review](23_Gap_Analysis_Review.md)
- [Run HIS and the AI agent locally](24_Local_Run_Guide.md)
- [Live chatbot test report (9 Dec 2026)](25_Chatbot_Live_Test_Report.md)
- [Professional QA report: every question and response, latency (9 Dec 2026)](26_Chatbot_QA_Report.md)
- [Voice chat: talk to HIS AI like a call, private speech-to-text (10 Dec 2026)](28_Voice_Chat.md)

## Open decisions

- Confirm pilot modules, API inventory and permission mappings with HIS owners.
- Confirm local-only inference requirement, hardware and model licensing.
- Confirm data classification, retention, hosting and privacy obligations.
- Confirm .NET support lifecycle and deployment environment.
- Approve budgets, latency targets and release gates before implementation.

## Reading order

01–06 discovery and design; 07–14 subsystem specifications; 15–17 optimization and quality; 18–21 delivery and operations; 22 implementation prompt.

## Reference starting points

- https://modelcontextprotocol.io/
- https://fastapi.tiangolo.com/
- https://docs.langchain.com/oss/python/langgraph/overview
- https://github.com/pgvector/pgvector
- https://ollama.com/
- https://docs.vllm.ai/
- https://learn.microsoft.com/aspnet/core/

Versions and compatibility must be verified during discovery.
