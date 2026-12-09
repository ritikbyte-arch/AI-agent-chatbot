# Business requirements

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** Product owner / hospital operations (role to be assigned).

## 1. Goal

Goal: deliver a platform-aware assistant that explains HIS features, trains staff, retrieves authorized live information and performs approved operations. Success means reduced training effort and fewer support requests without weakening HIS security.

## 2. Scope

Scope: start with Pharmacy, Staff Chat and Patient Registration; validate actual module availability. Expand through approved adapters. Users include staff, trainers, administrators and support teams.

## 3. Out of scope

Out of scope: autonomous clinical decisions, unrestricted SQL, autonomous privilege changes, training a foundation model, replacing HIS business logic.

## 4. Stakeholder needs

Stakeholder needs: staff need contextual help in English/Hinglish; trainers need approved lessons and progress; administrators need tool controls and audit; security owners need tenant isolation and revocation.

## 5. Measure baseline training completion time, support tickets per active user, task comp

Measure baseline training completion time, support tickets per active user, task completion rate and user satisfaction before pilot. Compare after pilot; do not claim savings before measurement.

## 6. Acceptance

Acceptance: module owners approve feature guides; staff complete sandbox exercises; security owner approves read-only pilot; write operations require separate release approval.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
