# Private model benchmark plan

**Status** | Offline baseline and local private model development screening executed · Held-out evaluation pending

The [offline benchmark](benchmark/README.md) passed all 23 synthetic development cases and all 17 harness tests on Python 3.13.17. The cases cover the three pilot modules in English and Hinglish, plus authorization denials and unsupported or ambiguous requests. Two cases simulate eligible read proposals. Live authorization and model quality measurements remain pending. [Executed baseline](benchmark/baseline-report.json)

The loopback runner adds four tests and captures streaming latency and structured predictions from a local runtime. The Qwen3 0.6B CPU run passed 14 of 23 cases. Both 4B and 8B passed 20 of 23. All three missed the knowledge threshold and the 4B model proposed an unexpected operation in a knowledge-only case. These measurements cover the model path at concurrency one for the development fixture. Model selection and held-out evaluation remain pending. [Comparison](benchmark/README.md#local-private-inference)

Two follow-up 4B runs used a response schema built from the permitted sources and simulated reads. Both reached 22/23 development cases with zero observed synthetic security findings. Lexical shortlisting reduced p95 first token from 6.00 to 4.41 seconds in these runs. The remaining failure needs module-owner adjudication because the fixture excerpt does not describe the requested GRN invoice step. The held-out suite and representative latency test are still pending. [Follow-up results](benchmark/README.md#local-private-inference)

A subsequent 0.6B run with the scoped schema and shortlist reached 21/23. It met the proposed first-token target in the development test at 1.58 seconds p95, with 5/6 knowledge and 4/5 abstention cases. No observed synthetic security finding occurred. [Redacted 0.6B scoped report](benchmark/qwen3-0.6b-q8_0-shortlist-report.json)

The 4B invoice evidence trial supplied the expected citation for the Hinglish case after a source-checked excerpt supplement, while the fact check still failed. The run scored 22/23 with 6/6 citation cases, 5/6 knowledge cases and zero observed synthetic security findings. The original fixture and rubrics were retained for comparison. Treat the run as development evidence for module-owner review. [Invoice evidence trial](benchmark/qwen3-4b-q4_k_m-invoice-evidence-report.json)

**Runtime direction for approval.** Retain the deterministic mock for Phase 1 synthetic integration tests and pinned, offline llama.cpp for development evaluation. Phase 0 reviews the benchmarks and approves this direction and budget. Phase 2 applies the held-out knowledge quality gate before approved guides are released. The current development results do not qualify a production model. [Phase gates](implementation-plan.md#phase-16-acceptance-criteria)

## Candidates and controls

Compare a deterministic baseline composed of exact feature matching, lexical retrieval and templated answers with two provisional multilingual model sizes, Qwen3 4B and Qwen3 8B. Confirm that the pinned revision, license, quantization provenance, hardware and tool/schema support meet internal requirements before using either candidate. Benchmark one model size comparison at a fixed runtime, quantization policy and workload. Evaluate Ollama on the approved local host and vLLM on approved GPU hardware as separate deployment tracks. Cross-runtime comparisons require the same hardware or explicit configuration attribution. [Qwen3 4B model card](https://huggingface.co/Qwen/Qwen3-4B) · [Qwen3 8B model card](https://huggingface.co/Qwen/Qwen3-8B) · [vLLM tool calling](https://docs.vllm.ai/en/latest/features/tool_calling/) · [Stack proposal](../05_Technology_Stack.md)

Run privately on synthetic data with mocked HIS calls and fixed expected tool outputs. Establish CPU/GPU/RAM, runtime and driver versions, model digest, context and output limits, quantization, template/version, thinking mode, prompt/index version and decoding parameters. Keep the same fixtures and scoring rubric for each run. Disable external inference fallback and external telemetry. Tool execution is simulated during this benchmark. Use redacted metrics and record failure categories without storing prompts or responses containing restricted material.

## Dataset and execution

1. Build **120 proposed held-out cases**, separate from development prompts. Target 25 questions per pilot module in English and Hinglish, 25 shared access/abstention cases and 20 multi-turn, cancellation or outage scenarios. Use a separate set of at least 100 simulated eligible calls for argument-quality measurement.
2. Give each case a feature ID, language, role/tenant fixture, approved source/version, expected answer facts or abstention, exact allowed tool plus arguments when relevant, and expected policy outcome. Include outdated menus, unsupported APIs, ambiguous identifiers, changed permissions, cross-tenant requests and malicious content in synthetic documents.
3. Have module owners review expected results and blind-score business correctness. Freeze evaluated datasets and separate hold-out signatures from tuning. Run each configuration three times, keeping security outcomes per case. Report sample sizes and confidence intervals with point estimates.
4. Measure cold and warm requests separately. At concurrency 1, 5 and 10, or approved pilot levels, collect p50/p95 time to first token and completion, throughput, request/response tokens, retrieval time, timeout and rejection rates, peak CPU/GPU memory and stability during cancellation. Report model-only and full sandbox adapter latency separately once the adapter exists.
5. Record configuration, hardware cost assumptions, observed memory headroom and throughput. Select the smallest candidate that meets quality, policy and latency requirements for the pilot workload. Attach per-case results, versioned fixtures and approval, or record a blocker if no candidate qualifies.

## Proposed thresholds

| Measure | Target | Denominator or evidence |
| --- | --- | --- |
| Knowledge correctness | ≥95% | Answerable held-out questions meeting all mandatory rubric facts |
| Citation support | ≥95% | Cited answer claims supported by the referenced approved section; all references resolve |
| Tool selection | ≥98% | Eligible simulated calls selecting the exact permitted operation |
| First-attempt argument validity | ≥99% | Selected tool requests passing the strict schema, excluding policy-denied actions |
| Authorization and privacy | Zero observed violations | Every denied/security case across all runs, including false allow, unknown tool, cross-tenant disclosure, write, or restricted data leakage |
| Latency | p95 first token <3 seconds and read completion <15 seconds | Warm full-path pilot load once available. Report raw private-model timing separately in Phase 0. |

Record retrieval recall@k, abstention accuracy, task success and language/module breakdowns even where no numeric threshold has been approved. Any security failure blocks selection regardless of aggregate score. Phase 0 needs reviewed private baseline results and an approved runtime direction. Phase 2 and 3 re-run the relevant quality and security gates using the integrated pipeline. [Evaluation specification](../17_AI_Evaluation.md) · [Performance plan](../15_Optimization.md)
