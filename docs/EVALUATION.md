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
| Date | Model | Placement (LLM / embedder / reranker) | tokens/s | Tool-call success | Peak VRAM |
|---|---|---|---|---|---|

### Retrieval ablation
| Date | Config | Recall@5 | Precision@5 | MRR@10 | NDCG@10 | Retrieval p50 (ms) |
|---|---|---|---|---|---|---|
| | Baseline (v1-like: 500-char chunks, dense top-5) | | | | | |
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
