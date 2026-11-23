# Roadmap

Tick items as they are completed (wired into the live path and tested). One phase may span several sessions.

## Phase 0: Setup
- [ ] `git init`, `.gitignore` verified, create GitHub repo (ask Ganesh: name, public/private)
- [ ] Install `uv`; `backend/pyproject.toml`; ruff + pytest configured
- [ ] `docker-compose.yml` for Postgres, Redis, SearXNG (JSON output enabled)
- [ ] `core/config.py` (pydantic-settings, `.env`), structured logging without content
- [ ] Update Ollama; pull `llama3.1:8b` and `qwen3:8b`
- [ ] Benchmark on RTX 4050: tokens/s, tool-calling reliability, VRAM with embedder/reranker on GPU vs CPU → record in EVALUATION.md, choose model (ADR)
- [ ] GitHub Actions skeleton: ruff + pytest

## Phase 1: Sample data and evaluation harness
- [ ] Research public TCET facts (web search) → notes in TEST_DATA.md
- [ ] `backend/scripts/generate_sample_docs.py`: ~25 global docs + private docs for 3 faculty (PDF, DOCX, 2 scanned PDFs)
- [ ] Golden set (~80 questions, JSONL) with expected doc/section/page and reference answers; Ganesh spot-checks
- [ ] `eval/metrics.py`: Recall@k, Precision@k, MRR, NDCG; `eval/run_retrieval.py` with configurable pipelines
- [ ] **Baseline**: reproduce v1 retrieval (500-char chunks, dense top-5) and record numbers

## Phase 2: Core backend
- [ ] SQLAlchemy models + Alembic migration (ARCHITECTURE §6)
- [ ] Auth: login/logout/me, Argon2, JWT httpOnly cookie, roles, `AuthUser` dependency
- [ ] `backend/scripts/seed_users.py` (1 admin, 3 faculty, fictional)
- [ ] Documents API: upload (validation, uuid names), list, delete; global vs private by role
- [ ] ARQ worker wiring; status transitions; health endpoint
- [ ] `tests/test_isolation.py` skeleton (grows each phase)

## Phase 3: Ingestion
- [ ] Loaders: PDF (PyMuPDF), DOCX, OCR fallback for image-only pages
- [ ] Structure-aware chunking: sections (parents) + ~300-token children with overlap
- [ ] Model registry: BGE-M3 loaded once; batch embedding
- [ ] Writes: Chroma per scope, bm25s per scope, sections table; SHA-256 dedupe; KB version bump
- [ ] Delete/replace reverses writes
- [ ] Ingest sample corpus via script

## Phase 4: Retrieval
- [ ] Dense and BM25 retrievers per scope; run in parallel across global + private
- [ ] RRF fusion; cross-encoder rerank; parent expansion
- [ ] Eval ablation: naive → +structured chunks → +hybrid RRF → +rerank → +parent expansion
- [ ] Choose reranker and k values from results (ADR)

## Phase 5: Answering
- [ ] Generation prompt with citations; SSE streaming
- [ ] Answerability gate: threshold → scikit-learn model; measure false refusals
- [ ] Redis answer cache with scoped keys and version invalidation
- [ ] Threads, messages, LangGraph Postgres checkpointer; condense step
- [ ] Summarise path (map-reduce)

## Phase 6: Agent and web search
- [ ] Embedding router
- [ ] Agent node with tools: `web_search`, `summarize_document`, `list_my_documents`
- [ ] PII scrubber + tests
- [ ] Permission flow: `interrupt()`, Always / Once / Deny, settings revoke, admin switch, audit log
- [ ] SearXNG integration; web results reranked; web answers not cached
- [ ] Long-term user preferences (LangGraph Store)

## Phase 7: Evaluation and optimisation
- [ ] RAGAS (faithfulness, answer relevancy, context precision, context recall) with Gemini judge on sample corpus
- [ ] Latency p50/p95: cache hit, retrieval, first token, total
- [ ] FAISS vs Chroma benchmark
- [ ] Tune chunk size, k, gate threshold; record before/after

## Phase 8: Frontend
- [ ] Login, chat with streaming and source chips (🌐 / 🔒 / 🔎)
- [ ] Permission modal; settings page (revoke "Always allow")
- [ ] My documents page with status; admin pages (global docs, users, stats, web switch)

## Phase 9: Ship
- [ ] Full Docker Compose (API, worker, Postgres, Redis, SearXNG; Ollama native)
- [ ] CI: ruff, pytest, isolation test, retrieval eval smoke on a tiny subset
- [ ] README: quick start, architecture diagram, results table, screenshots, demo recording

## Phase 10: Résumé and portfolio
- [ ] Rewrite résumé project bullets using only EVALUATION.md numbers
- [ ] Update portfolio project entry (`My Resume/react-portfolio/src/portfolio-data.md`)
