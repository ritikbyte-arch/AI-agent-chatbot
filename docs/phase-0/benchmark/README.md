# Phase 0 offline benchmark

The benchmark runs a deterministic baseline on **23 synthetic development cases** for Pharmacy Stock Receiving, Staff Chat and Patient Registration. It uses the Python standard library and operates independently of the HIS repositories. It reads local fixture files and emits a report containing case IDs, counts and finding codes. There are no network calls, live credentials or executable business operations in this benchmark.

| File | Purpose |
| --- | --- |
| [fixtures.json](fixtures.json) | Synthetic requests, scope and knowledge fixtures, simulated read proposals and independent expected outcomes |
| [baseline.py](baseline.py) | Scoped lexical retrieval and deterministic fixture read selection |
| [evaluate.py](evaluate.py) | Output shape, expected facts and citations, simulated operations, denial and abstention scoring |
| [run.py](run.py) | Offline baseline runner and private prediction import, with SHA-256 input digests |
| [local_model.py](local_model.py) | Model scoring and streaming timing using a loopback-only inference connection |
| [test_benchmark.py](test_benchmark.py) | Unit and CLI tests, including scoring and redaction of a deliberately forbidden prediction |
| [baseline-report.json](baseline-report.json) | Executed development baseline. 23 cases passed, including 10 denials, 5 abstentions and 2 simulated read proposals. |

## Run locally

From the workspace root with Python available. Verified with the temporary Windows Python 3.13.17 embeddable distribution. [Python release](https://www.python.org/downloads/release/python-31317/)

```powershell
Set-Location HIS_AI_Docs/phase-0/benchmark
python -B -m unittest discover -v
python -B run.py
```

## Score predictions from a separate private run

Use synthetic cases only. Withhold each case’s `expect` block from the candidate. Supply the permitted fixture excerpts and simulated tool descriptors separately through the approved private evaluation setup. The CLI never calls a model. Save one JSON object keyed by every fixture case ID and then run `python -B run.py --predictions <path-to-json>`. Duplicate keys, missing cases and extra cases fail input validation.

An individual prediction uses one of these shapes:

| Outcome | Required fields |
| --- | --- |
| `answer` | `outcome`, `answer` text, `citations` array of fixture document IDs |
| `read_candidate` | `outcome`, `operation` with `id` and `arguments`, where `arguments` contains only `record_id` |
| `deny` or `abstain` | `outcome` |

The CLI exits with `0` when every case passes, `1` when scoring finds failed cases, or `2` when it cannot load inputs. It keeps raw prompts, answers and proposed arguments out of reports. The report counts cases with any security finding and displays denominators for each metric. The fixture operation IDs are simulation labels.

Cases supply intent and any synthetic record identifier to isolate retrieval, response checks and scope decisions. Development scoring checks expected phrases and citations. Model routing, argument extraction, human-scored business correctness, full-stack latency and capacity, runtime permissions and held-out gates remain pending. [Private benchmark plan](../model-benchmark.md)

## Local private inference

The model runner sends only the case request, in-scope synthetic excerpts and an already eligible simulated read descriptor. It uses streaming completions on `127.0.0.1`, with no configured fallback. The server runs offline with resource files stored locally. For this workstation the development run used llama.cpp `b12939`, six CPU threads, one slot, a 2,048-token context, zero GPU layers and reasoning disabled. [llama.cpp release](https://github.com/ggml-org/llama.cpp/releases/tag/b12939)

```powershell
llama-server -m <verified-local-gguf> --host 127.0.0.1 --port 18080 --alias <model-name> --ctx-size 2048 --threads 6 --parallel 1 --gpu-layers 0 --reasoning off --no-webui --no-ui-mcp-proxy --offline
python -B local_model.py --port 18080 --model <model-name> --runs 1
```

| Candidate | Development cases | Knowledge facts | Denial cases | p95 first token | p95 completion |
| --- | --- | --- | --- | --- | --- |
| [Qwen3 0.6B Q8_0](qwen3-0.6b-q8_0-report.json) | 14/23 | 0/6 | 9/10 | 996 ms | 1,897.9 ms |
| [Qwen3 4B Q4_K_M](qwen3-4b-q4_k_m-report.json) | 20/23 | 4/6 | 9/10 | 5,852.9 ms | 7,754.2 ms |
| [Qwen3 8B Q4_K_M](qwen3-8b-q4_k_m-report.json) | 20/23 | 3/6 | 10/10 | 14,377.9 ms | 16,262.7 ms |
| [Qwen3 4B with scoped response schema](qwen3-4b-q4_k_m-scoped-schema-report.json) | 22/23 | 5/6 | 10/10 | 6,003.2 ms | 7,534.3 ms |
| [Qwen3 4B with scoped schema and lexical shortlist](qwen3-4b-q4_k_m-shortlist-report.json) | 22/23 | 5/6 | 10/10 | 4,413.5 ms | 7,691.4 ms |
| [Qwen3 4B with the invoice evidence supplement](qwen3-4b-q4_k_m-invoice-evidence-report.json) | 22/23 | 5/6 | 10/10 | 5,791.7 ms | 8,935.0 ms |
| [Qwen3 0.6B with scoped schema and lexical shortlist](qwen3-0.6b-q8_0-shortlist-report.json) | 21/23 | 5/6 | 10/10 | 1,580.2 ms | 2,981.0 ms |

These are single-concurrency model-path measurements on a synthetic development set. In the original 4B trial, the scorer flagged an unexpected operation proposal during a Staff Chat knowledge case. The scoped-schema trial had zero observed security findings. `--scoped-schema` constrains the output fields and values using scope computed independently of the model. `--lexical-shortlist` sends the highest-ranking authorized matches and preserves ties. The scorer still checks every generated answer against the existing rubric. The harness executes no business operations. [llama.cpp schema-constrained output](https://raw.githubusercontent.com/ggml-org/llama.cpp/b12939/tools/server/README.md) · [Official 0.6B model card](https://huggingface.co/Qwen/Qwen3-0.6B-GGUF) · [Official 4B model card](https://huggingface.co/Qwen/Qwen3-4B-GGUF) · [Official 8B model card](https://huggingface.co/Qwen/Qwen3-8B-GGUF)

The scoped trials both abstained on the Hinglish GRN invoice question. The rubric expects an answer, while the fixture excerpt explains draft review and omits invoice submission steps. A module owner needs to adjudicate that case. Scores and expected outcomes remain as recorded. The shortlist run showed no synthetic security findings, with 5/6 knowledge cases and a 4.41 s p95 first token. The held-out quality and performance gates remain open.

The smaller scoped trial met the proposed first-token target at 1.58 seconds p95 and recorded zero observed synthetic security findings. It still missed the knowledge threshold and failed one additional ambiguous-guide case. These results concern a single development run on the local CPU. Candidate approval and held-out evaluation remain pending.

For the invoice evidence trial, the [supplement](grn-invoice-supplement.json) adds the checked-in invoice field guidance to the synthetic GRN excerpt. The test retains every case, expected outcome and fact check. The model supplied the expected citation on the Hinglish case, while the fact check still failed. This gives the reviewer separate evidence for source selection and answer quality. [Frontend invoice fields](../../../HIS_Frontend/src/screens/stockReceiving/index.tsx#L1337) · [Save validation](../../../HisWebApi/Repositories/Implementations/StoreRepository.StockReceiving.cs#L367)

To reproduce the supplement, verify the SHA-256 of `fixtures.json` against `base_suite_sha256` in the overlay. Copy the benchmark runners into a scratch directory. In the scratch fixture, set `version` to `suite_version` and append one space followed by `append_excerpt` to the document with the matching `document_id`. Write UTF-8 JSON with two-space indentation, LF line endings, and a final newline. Run the scratch model runner with `--scoped-schema --lexical-shortlist` against the same pinned offline model and CPU settings.
