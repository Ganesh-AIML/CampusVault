# Evaluation

**This file is the only source of numbers for the README, résumé and portfolio.** Every result row needs a date, the commit or config, and the script that produced it. Empty tables mean "not measured yet". Never fill them by hand.

## Dataset
Golden set in `backend/eval/datasets/golden.jsonl` (see TEST_DATA.md). Each item:
```json
{"id": "g-012", "user": "faculty_mehta", "question": "...", "answerable": true,
 "kb": "global", "relevant": [{"doc": "academic-rules-2026", "section": "4.2", "page": 4, "grade": 2}],
 "reference_answer": "..."}
```
Grades: 2 = the section that answers it, 1 = same document but supporting, 0 = not relevant.

## Metrics
| Area | Metric | Script |
|---|---|---|
| Retrieval | Recall@5, Precision@5, MRR@10, NDCG@10 | `eval/run_retrieval.py` |
| Generation | RAGAS: faithfulness, answer relevancy, context precision, context recall | `eval/run_ragas.py` |
| Gate | Precision / recall of "answerable", false-refusal rate | `eval/run_retrieval.py --gate` |
| Isolation | Cross-user leaks (must be 0) | `tests/test_isolation.py` |
| Latency | p50 / p95 for cache hit, retrieval, first token, total | `eval/run_latency.py` |

## Results

### Phase 0: Hardware / model benchmark
Script: `eval/bench_models.py` (defaults: num_ctx 8192, 3 runs x 256 tokens, temperature 0). Report: `backend/eval/reports/bench_models_20261123T142959.json`. RTX 4050 Laptop 6 GB (driver 610.91), Ollama 0.40.17, torch 2.14.1+cu130, Q4_K_M models. Embedder BAAI/bge-m3 and reranker BAAI/bge-reranker-v2-m3, fp16 on GPU. Tool calls: 20 prompts that need a tool (valid = right tool, valid arguments) and 5 that need none. One run per scenario, so small differences (about 1 tok/s) are noise.

| Date | Model | Placement (LLM / embedder / reranker) | Gen tokens/s | Prompt tokens/s | LLM layers on GPU | Tool-call success | Peak VRAM (MiB) | Query embed p50 (ms) | Rerank 20 p50 (ms) |
|---|---|---|---|---|---|---|---|---|---|
| 2026-11-23 | llama3.1:8b | GPU / none / none | 16.2 | 1057.5 | 68% | 20/20 valid; 2/5 correctly no tool | 4115 | | |
| 2026-11-23 | llama3.1:8b | GPU / GPU / GPU | 9.9 | 128.9 | 68% | | 5894 | 124.9 | 278.4 |
| 2026-11-23 | llama3.1:8b | GPU / CPU / CPU | 15.4 | 1087.7 | 68% | | 4235 | 482.4 | 17916.5 |
| 2026-11-23 | qwen3:8b (think off) | GPU / none / none | 11.3 | 978.9 | 64% | 19/20 valid; 5/5 correctly no tool | 4241 | | |
| 2026-11-23 | qwen3:8b (think off) | GPU / GPU / GPU | 12.1 | 894.8 | 64% | | 5886 | 64.7 | 254.0 |
| 2026-11-23 | qwen3:8b (think off) | GPU / CPU / CPU | 12.8 | 958.7 | 64% | | 4230 | 99.8 | 18871.3 |

Failures: llama3.1:8b called a tool on 3 of 5 "no tool" prompts (web_search twice, for rephrasing and translating). qwen3:8b picked list_my_documents instead of summarize_document once. Decision: ADR-020.

### Retrieval ablation
| Date | Config | Recall@5 | Precision@5 | MRR@10 | NDCG@10 | Retrieval p50 (ms) |
|---|---|---|---|---|---|---|
| 2026-11-23 | Baseline (v1-like: per-page 500-char chunks, BGE-M3 dense, no OCR); commit 4662577, `eval/run_retrieval.py --pipeline baseline`, 60 scored golden items, 583 chunks | 0.792 | 0.320 | 0.782 | 0.738 | 32.0 |
| | + structure-aware chunks | | | | | |
| | + hybrid BM25 + dense (RRF) | | | | | |
| | + cross-encoder rerank | | | | | |
| | + parent expansion | | | | | |

### Answerability gate
| Date | Method | Precision | Recall | False-refusal rate |
|---|---|---|---|---|

### RAGAS
| Date | Pipeline | Judge | Faithfulness | Answer relevancy | Context precision | Context recall |
|---|---|---|---|---|---|---|

### Latency
| Date | Path | p50 (ms) | p95 (ms) |
|---|---|---|---|

### Vector store
| Date | Store | Index size | Query p50 (ms) | Query p95 (ms) |
|---|---|---|---|---|
