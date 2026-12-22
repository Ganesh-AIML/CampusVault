# Roadmap

Tick items as they are completed (wired into the live path and tested). One phase may span several sessions.

## Phase 0: Setup
- [x] `git init`, `.gitignore` verified, create GitHub repo (ask Ganesh: name, public/private)
- [x] Install `uv`; `backend/pyproject.toml`; ruff + pytest configured
- [x] `docker-compose.yml` for Postgres, Redis, SearXNG (JSON output enabled)
- [x] `core/config.py` (pydantic-settings, `.env`), structured logging without content
- [x] Update Ollama; pull `llama3.1:8b` and `qwen3:8b`
- [x] Benchmark on RTX 4050: tokens/s, tool-calling reliability, VRAM with embedder/reranker on GPU vs CPU → record in EVALUATION.md, choose model (ADR)
- [x] GitHub Actions skeleton: ruff + pytest

## Phase 1: Sample data and evaluation harness
- [x] Research public TCET facts (web search) → notes in TEST_DATA.md
- [x] `backend/scripts/generate_sample_docs.py`: ~25 global docs + private docs for 3 faculty (PDF, DOCX, 2 scanned PDFs)
- [x] Golden set (~80 questions, JSONL) with expected doc/section/page and reference answers; Ganesh spot-checks
- [x] `eval/metrics.py`: Recall@k, Precision@k, MRR, NDCG; `eval/run_retrieval.py` with configurable pipelines
- [x] **Baseline**: reproduce v1 retrieval (500-char chunks, dense top-5) and record numbers

## Phase 2: Core backend
- [x] SQLAlchemy models + Alembic migration (ARCHITECTURE §6)
- [x] Auth: login/logout/me, Argon2, JWT httpOnly cookie, roles, `AuthUser` dependency
- [x] `backend/scripts/seed_users.py` (1 admin, 3 faculty, fictional)
- [x] Documents API: upload (validation, uuid names), list, delete; global vs private by role
- [x] ARQ worker wiring; status transitions; health endpoint
- [x] `tests/test_isolation.py` skeleton (grows each phase)

## Phase 3: Ingestion
- [x] Loaders: PDF (PyMuPDF), DOCX, OCR fallback for image-only pages
- [x] Structure-aware chunking: sections (parents) + ~300-token children with overlap
- [x] Model registry: BGE-M3 loaded once; batch embedding
- [x] Writes: Chroma per scope, bm25s per scope, sections table; SHA-256 dedupe; KB version bump
- [x] Delete/replace reverses writes
- [x] Ingest sample corpus via script

## Phase 4: Retrieval
- [x] Dense and BM25 retrievers per scope; run in parallel across global + private
- [x] RRF fusion; cross-encoder rerank; parent expansion
- [x] Eval ablation: naive → +structured chunks → +hybrid RRF → +rerank → +parent expansion
- [x] Choose reranker and k values from results (ADR)

## Phase 5: Answering
- [x] Generation prompt with citations; SSE streaming
- [x] Answerability gate: threshold → scikit-learn model; measure false refusals
- [x] Redis answer cache with scoped keys and version invalidation
- [x] Threads, messages, LangGraph Postgres checkpointer; condense step
- [x] Summarise path (map-reduce)

## Phase 6: Agent and web search
- [x] Embedding router
- [x] Agent node with tools: `web_search`, `summarize_document`, `list_my_documents`
- [x] PII scrubber + tests
- [x] Permission flow: `interrupt()`, Always / Once / Deny, settings revoke, admin switch, audit log
- [x] SearXNG integration; web results reranked; web answers not cached
- [x] Long-term user preferences (LangGraph Store)

## Phase 7: Evaluation and optimisation
- [x] RAGAS (faithfulness, answer relevancy, context precision, context recall) on the sample corpus (judge: local qwen3:8b, Ganesh's choice; Gemini supported)
- [x] Latency p50/p95: cache hit, retrieval, first token, total (before and after GPU memory tuning)
- [x] FAISS vs Chroma benchmark (623 real and 50k synthetic vectors)
- [x] Tune chunk size, k, gate threshold; record before/after (ADR-024, ADR-029)

## Phase 8: Frontend (UI spec: PRD "UI requirements"; ADR-025)
- [x] Design research: current AI chat UIs (Gemini, Claude, ChatGPT, Perplexity); pick components and tokens
- [x] Backend for projects: `projects` table, `threads.project_id`, `documents.project_id`, project KB scope, API, isolation tests
- [x] Backend for effort: `effort` on `POST /threads/{id}/messages` (low / medium / high), measured with run_retrieval
- [x] Layout: fixed sidebar (New chat, New project + projects, Conversations) with fixed profile and settings at the bottom
- [x] Login, chat with streaming and source chips (🌐 / 🔒 / 🔎 / project), send and stop buttons
- [x] Input "+" drawer: upload files, effort slider
- [x] Permission prompt; settings page (revoke "Always allow")
- [x] My documents page with status; admin pages (global docs, users, stats, web switch)

## Phase 9: Ship
- [x] Full Docker Compose (API, worker, Postgres, Redis, SearXNG; Ollama native)
- [x] CI: ruff, pytest, isolation test, retrieval eval smoke on a tiny subset
- [x] README: quick start, architecture diagram, results table, screenshots
- [ ] Demo recording (optional, Ganesh)

## Phase 10: Résumé and portfolio
- [x] Rewrite résumé project bullets using only EVALUATION.md numbers (ELIP-tailored résumé)
- [x] Update portfolio project entry (`My Resume/react-portfolio/src/portfolio-data.md`)
