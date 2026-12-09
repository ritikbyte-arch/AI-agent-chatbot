# Platform discovery and feature inventory

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** HIS module owners (role to be assigned).

## 1. Inventory each module

Inventory each module: feature ID, display name, route, controller/action, OpenAPI operation ID, DTO, stored procedure, permission, tenant scope, validation, side effects, error envelope, training owner and version.

## 2. Extract C# symbols via Roslyn, React routes via AST, OpenAPI schemas and SQL definiti

Extract C# symbols via Roslyn, React routes via AST, OpenAPI schemas and SQL definitions. Never ingest secrets, connection strings, patient exports or unreviewed production logs.

## 3. Seed inventory candidates

Seed inventory candidates: Pharmacy GRN, Staff Chat conversations/messages/attachments, Patient Registration. These are candidates, not verified API contracts.

## 4. Interview module owners; compare source, SOP and sandbox behavior; record contradicti

Interview module owners; compare source, SOP and sandbox behavior; record contradictions and resolve before publication. Map feature dependencies and unavailable APIs.

## 5. Deliver a reviewed registry and coverage report

Deliver a reviewed registry and coverage report: approved features / discovered features; approved tools / eligible operations; lessons / training features. Track unknowns rather than inventing functionality.

## 6. Gate

Gate: each pilot feature has an owner, permission mapping, approved workflow, test fixture and release version.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
