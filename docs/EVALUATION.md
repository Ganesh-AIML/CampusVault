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


Isolation: every retrieval report above (2026-11-23 to 2026-12-22, all 80 golden questions per run, including the 8 isolation probes asked by a faculty member who does not own the document) has `isolation_leaks: 0`: no passage from another user's private KB was returned. Project isolation is covered by `tests/test_isolation.py`.

### Chunk size
Script: `uv run python -m eval.run_retrieval --pipeline chunks150 chunks300 chunks500` (2026-12-22, commit 9be6332). In-memory copy of the full pipeline (hybrid, rerank top 20, best chunk per section) over chunks cut by the app's own loader and chunker; overlap is one sixth of the chunk size (the live setting is 300 / 50). Reports `retrieval_chunks{150,300,500}_20261222T083633Z.json`.

| Chunk size (tokens) | Chunks | Recall@5 | Precision@5 | MRR@10 | NDCG@10 | Retrieval p50 (ms) |
|---|---|---|---|---|---|---|
| 150 | 736 | 0.858 | 0.270 | 0.913 | 0.880 | 246.1 |
| 300 (live) | 623 | 0.867 | 0.273 | 0.911 | 0.880 | 292.5 |
| 500 | 609 | 0.867 | 0.273 | 0.911 | 0.880 | 349.4 |

Chunks follow section boundaries first, and most sections of the sample corpus are shorter than 300 tokens, so 300 and 500 produce almost the same chunks and the same ranking; 150 splits sections and loses a little recall. 300 stays (ADR-029). Caveat: in this in-process run two scanned PDFs (`ese-circular-nov-dec-2026`, `holiday-list-2026`) yielded no text, so their questions miss in all three rows alike; the comparison between sizes is still fair, but these absolute numbers are not the live ones above.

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
| 2026-11-24 | + similarity may pick summarise only when the message has a summary word (fix after golden question g-005 was summarised instead of answered in a live run, ADR-029) | 0.969 | 1.000 | 1.000 | 0.875 | `router_20261124T164143Z.json` |

The second run's extra miss sends a summary request to the question path, which still answers from the documents; no question was routed to small talk (the costly error: no retrieval) in either run. Since 2026-11-24 the script also routes the 80 golden questions, which must all stay on the question path: 80/80. The one held-out miss left ("what does the mentor mentee guidelines document cover overall") has no summary word and is answered from the documents instead.

### Effort levels (ADR-025, ADR-028)
Script: `uv run python -m eval.run_retrieval --pipeline effort_low effort_medium effort_high` (the chat graph's own `EFFORT_RETRIEVAL` configs; live retriever, 60 scored golden items). Each level is scored at k = the number of passages it gives the LLM. Commit 51d4469, report `retrieval_effort_*_20261222T074618Z.json`. Retrieval time is not reported here: the GPU was shared with a RAGAS judge during this run (see Latency).

| Date | Effort | Reranker sees | Passages to the LLM | Recall@k | Precision@k | MRR@10 | NDCG@10 |
|---|---|---|---|---|---|---|---|
| 2026-12-22 | Low | fused top 20 | 3 | 0.844 | 0.433 | 0.908 | 0.858 |
| 2026-12-22 | Medium (default) | fused top 20 | 5 | 0.883 | 0.277 | 0.912 | 0.874 |
| 2026-12-22 | High | fused top 40 | 8 | 0.942 | 0.188 | 0.903 | 0.881 |

Medium reproduces the ADR-023 row from 2026-11-23 (Recall@5 0.883). High finds the answering section for about 3 more of the 60 questions than Medium, at the cost of a longer prompt.

### RAGAS
| Date | Pipeline | Judge | Faithfulness | Answer relevancy | Context precision | Context recall |
|---|---|---|---|---|---|---|
| 2026-12-22 | Live graph, hybrid + rerank, top 5 passages to the LLM (= medium effort); qwen3:8b answers | qwen3:8b, local (ADR-030) | 0.893 | 0.895 | 0.925 | 0.970 |

Run: `eval.run_ragas generate --top-n 5` then `judge --judge ollama`, backend as of 12:32 IST 2026-12-22 (before the Phase 8 merge; retrieval and answering unchanged by it except effort). 60 answerable golden questions: 50 answered from the KB (answer rate 0.833), 10 not answered from the KB (no cited answer); the four metrics are the mean over the 50 answered items. Reports: `ragas_answers_20261222T070259Z.json`, `ragas_scores_20261222T070259Z_ollama_qwen3-8b.json`. The judge is the answering model itself, so the scores lean optimistic (self-preference); read them as a baseline for comparing configurations, not as absolute quality.

### Latency
Script: `uv run python -m eval.run_latency` (live graph in-process, all 80 golden questions with their follow-up history, then the 50 answered ones repeated for cache hits; web search stubbed so nothing leaves the machine). RTX 4050 6 GB, qwen3:8b, top 5 passages (medium effort), num_ctx 8192. "First token" is from the question arriving to the first answer token; "No KB answer" ends at the refusal or the web-permission prompt.

| Date | Path | p50 (ms) | p95 (ms) |
|---|---|---|---|
| 2026-12-22 | Cache hit, total (n=49) | 206.2 | 1794.0 |
| 2026-12-22 | KB answer: retrieval (n=50) | 549.5 | 3354.2 |
| 2026-12-22 | KB answer: first token (n=50) | 1944.3 | 8743.5 |
| 2026-12-22 | KB answer: total (n=50) | 6652.3 | 13746.1 |
| 2026-12-22 | No KB answer: to refusal or permission prompt (n=30) | 3104.9 | 8331.0 |

Final run above: commit ff5e92b (query embedder on the CPU by default, ADR-029), report `latency_20261222T090420Z.json`; prompt 989 tokens p50, prompt evaluation 857 ms p50; Ollama placed qwen3:8b 63% on the GPU. The p95 rows include the first questions after a cold start and the follow-ups that need the condense step.

Before tuning (2026-11-24, commit ea4bc95, embedder on the GPU, report `latency_20261124T170459Z.json`, same 80 questions): cache hit 103.8 / 3465.1, retrieval 338.0 / 466.6, first token 6199.2 / 10628.9, total 10103.7 / 22611.0, no KB answer 4822.8 / 6168.8 (p50 / p95 ms). Prompt evaluation took 3371.7 ms p50 for a 989-token prompt (857 ms after tuning) because Windows had paged part of the LLM's GPU memory into system RAM.

**GPU memory experiment** (2026-12-22, commit 9be6332, `eval.run_latency --limit 30`, fresh model load each time; GPU memory from the Windows `GPU Process Memory` counters, maximum during the run):

| Config | Prompt eval p50 (ms) | Retrieval p50 (ms) | First token p50 / p95 (ms) | Total p50 / p95 (ms) | LLM GPU memory: dedicated / shared (MB) | API process GPU (MB) |
|---|---|---|---|---|---|---|
| E0: defaults (embedder and reranker on GPU) | 6526.1 | 422.6 | 7511.4 / 9565.9 | 12188.5 / 23222.4 | 4137 / 2870 | 2761 |
| E1: `EMBED_DEVICE=cpu` (chosen) | 809.4 | 527.5 | 1679.9 / 3380.8 | 5055.7 / 10041.2 | 4137 / 1962 | 1645 |
| E2: E1 + `LLM_NUM_CTX=4096` | 730.2 | 406.0 | 1451.8 / 2877.9 | 4265.4 / 8459.1 | 4154 / 1618 | 1645 |

Reports `latency_20261222T084450Z.json` (E0), `...084913Z.json` (E1), `...085303Z.json` (E2); 26 of the 30 questions answered from the KB in each. E2 is a little faster but a 4096 context cannot hold high effort's passages (up to 16,000 characters) with the prompt, so E1 is the default (ADR-029).

### Vector store
| Date | Store | Index size | Query p50 (ms) | Query p95 (ms) |
|---|---|---|---|---|
| 2026-11-24 | Chroma 1.5.9 server (HNSW, cosine), queried over HTTP; 623 BGE-M3 vectors (all KB collections) | 67.9 MB (whole /data dir, includes texts, metadata, test DB) | 12.1 | 24.7 |
| 2026-11-24 | FAISS IndexFlatIP (exact), in-process, same vectors | 2.6 MB | 0.1 | 0.1 |
| 2026-11-24 | FAISS IndexHNSWFlat (M 32, efSearch 64), in-process | 2.7 MB | 0.1 | 0.2 |
| 2026-12-22 | Chroma, 50,472 vectors (real + 50,000 synthetic) | 355.7 MB | 34.0 | 96.8 |
| 2026-12-22 | FAISS flat, same 50,472 vectors | 206.7 MB | 13.9 | 21.2 |
| 2026-12-22 | FAISS HNSW (M 32, efSearch 64), same vectors | 220.5 MB | 0.4 | 1.1 |

Script: `uv run python -m eval.bench_vector_store` (80 golden questions as queries, each searching the global collection plus the asker's private one, top 20 each; report `vector_store_20261124T164352Z.json`). Top-20 results agree with exact search: recall@20 1.000 for Chroma and FAISS flat, 0.9997 for FAISS HNSW. At this corpus size the store is not the bottleneck: Chroma's 12 ms is mostly the HTTP round trip, next to about 280 ms for reranking and several seconds for the LLM. Chroma stays (ADR-021: one server shared by the API and the worker, metadata filters, deletes by document); FAISS would need its own persistence, locking and id mapping.

At scale (`--scale 50000 --noise 0.02`, commit 0011efc, report `vector_store_20261222T083257Z.json`): 50,000 synthetic vectors are real chunk vectors plus Gaussian noise (std 0.02), added to the global scope; FAISS build time 15.7 s. Recall@20 against exact search: FAISS flat 1.000, FAISS HNSW 0.743, Chroma 0.430 (default HNSW settings). The noisy copies sit very close to their originals, so the true top 20 is full of near ties, which is a hard case for approximate search; treat these recalls as a stress test, not the real corpus. What it does show: past tens of thousands of vectors, exact search costs about 14 ms in-process, Chroma's default index trades recall for speed, and raising the HNSW search width (efSearch) would be the first tuning step at that size.
