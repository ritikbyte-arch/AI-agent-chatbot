# AI quality and evaluation plan

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** AI QA / module owners (role to be assigned).

## 1. Build golden dataset with feature ID, question, language, role, tenant, expected sour

Build golden dataset with feature ID, question, language, role, tenant, expected sources, expected tool/arguments, expected refusal or answer rubric. Use synthetic records; separate development and held-out test sets.

## 2. Pilot target proposals

Pilot target proposals: knowledge correctness ≥95%, tool selection ≥98%, valid arguments ≥99%, citations supported ≥95%, zero observed unauthorized execution and cross-tenant leakage. These are targets, not measured outcomes.

## 3. Score retrieval recall@k, answer groundedness, citation precision, task success, abst

Score retrieval recall@k, answer groundedness, citation precision, task success, abstention accuracy and latency. Human module owners adjudicate business correctness; model judges are supplementary.

## 4. Include ambiguous requests, outdated UI, conflicting documents, permission changes, a

Include ambiguous requests, outdated UI, conflicting documents, permission changes, adversarial retrieved content, missing data and multilingual terminology. Repeat nondeterministic tests across runs.

## 5. Compare model candidates on same dataset and hardware

Compare model candidates on same dataset and hardware. Track cost, latency and quality; publish regression report per prompt/model/index version. Block release on security failures regardless of average score.

## 6. Feedback enters review queue; never automatically train on user messages

Feedback enters review queue; never automatically train on user messages. Fine-tune only after evidence of persistent behavior gaps and approved dataset governance.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
