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
| 2026-11-23 | + structure-aware chunks and OCR, dense only (live retriever over the ingested stack: 623 chunks, global + own private KB) | 0.822 | 0.247 | 0.828 | 0.797 | 46.0 |
| 2026-11-23 | + hybrid BM25 + dense (RRF k=60, 20 per list) | 0.758 | 0.227 | 0.787 | 0.771 | 59.5 |
| 2026-11-23 | + cross-encoder rerank (bge-reranker-v2-m3, fused top 20) | 0.883 | 0.277 | 0.915 | 0.887 | 278.8 |
| 2026-11-23 | + parent expansion (chosen, ADR-023) | 0.883 | 0.277 | 0.915 | 0.887 | 278.9 |
| 2026-11-23 | Variant: dense + rerank + parent expansion, no BM25 | 0.883 | 0.277 | 0.898 | 0.871 | 275.0 |
| 2026-11-23 | Variant: full, reranking the fused top 40 | 0.900 | 0.283 | 0.903 | 0.881 | 405.2 |

Live rows: `uv run python -m eval.run_retrieval --pipeline dense hybrid rerank full dense_rerank full_pool40` on the RTX 4050 (query embedding and reranking on CUDA fp16), after `scripts.ingest_sample` (CPU embeddings). Reports: `backend/eval/reports/retrieval_*_20261123T15*.json`. Same 60 scored items, so one item is about 0.017 of recall; differences under about 0.03 are within noise.

Reading the table:
- Structure-aware chunks plus OCR lift the scanned documents from Recall@5 0.20 to 0.80 (5 items), and section-aligned chunks raise MRR. Precision@5 drops versus the baseline because the baseline's several 500-character pieces of one page often all hit the same labelled section; one chunk per section is the better unit for answering.
- BM25 fused with equal weight hurts before reranking (paraphrased questions fall from 0.865 to 0.656 Recall@5): keyword lists push in chunks that share words but not meaning. After the cross-encoder, the hybrid pool beats dense-only on ranking (MRR 0.915 vs 0.898) and on scans and follow-ups, so BM25 stays as a candidate source.
- Parent expansion does not change these retrieval metrics because most sections fit in one chunk; it is kept for answer quality (whole sections as context), to be measured with RAGAS.
- Weak spots left: follow-up questions (need the condense step, Phase 5) and multi-part questions (Recall@5 0.833).

### Answerability gate
Script: `uv run python -m eval.run_gate` (live retriever, ADR-023 config, top 5; 60 answerable vs 20 not: 12 unanswerable + 8 isolation probes asked by a non-owner). Leave-one-out cross-validation: each item is scored by a rule fitted on the other 79. Report: `backend/eval/reports/gate_20261123T154843Z.json`. Questions are used as written (follow-ups not condensed), so follow-up items count against recall here.

| Date | Method | Precision | Recall | False-refusal rate | False-answer rate |
|---|---|---|---|---|---|
| 2026-11-23 | Threshold on top-1 rerank score (Youden's J) | 0.979 | 0.767 | 0.233 | 0.050 |
| 2026-11-23 | Logistic regression on top1, gap, mean3, agree; p >= 0.5 (chosen, ADR-024) | 0.979 | 0.783 | 0.217 | 0.050 |

Same logistic regression at lower cut-offs (leave-one-out): p >= 0.4 gives false refusals 0.167 / false answers 0.15; p >= 0.3 gives 0.083 / 0.40. Most refused answerable items are paraphrases with a low reranker score even though the right section is retrieved first (for example "remedial classes" vs a section titled "Students Below 10"), and follow-ups asked without their context.

### Router (ADR-007)
Script: `uv run python -m eval.run_router` on `backend/eval/datasets/router.jsonl` (32 held-out utterances: 14 question, 10 small talk, 8 summarise; none is a router example). BGE-M3 on CUDA, margin 0.05.

| Date | Router examples | Accuracy | Question recall | Small-talk precision | Summarise recall | Report |
|---|---|---|---|---|---|---|
| 2026-11-23 | initial set | 0.969 | 0.929 | 1.000 | 1.000 | `router_20261123T163202Z.json` |
| 2026-11-23 | + "which documents do I have", "list my uploaded files" as question examples (added after the live smoke test routed that question to small talk) | 0.938 | 0.929 | 1.000 | 0.875 | `router_20261123T164835Z.json` |

The second run's extra miss sends a summary request to the question path, which still answers from the documents; no question was routed to small talk (the costly error: no retrieval) in either run.

### RAGAS
| Date | Pipeline | Judge | Faithfulness | Answer relevancy | Context precision | Context recall |
|---|---|---|---|---|---|---|

### Latency
| Date | Path | p50 (ms) | p95 (ms) |
|---|---|---|---|

### Vector store
| Date | Store | Index size | Query p50 (ms) | Query p95 (ms) |
|---|---|---|---|---|
