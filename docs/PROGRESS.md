# Progress Log

Newest entry first. Each entry: date, done, next, blockers / open questions.

---

## 2026-12-22: Phase 7 evaluation runs, final docs

**Done**
- RAGAS judge switched from Gemini to the local qwen3:8b through Ollama's OpenAI-compatible endpoint, by Ganesh's choice (no API key, nothing leaves the machine). Gemini stays supported in `eval/run_ragas.py`. New answers generated and judged; reports in `backend/eval/reports/ragas_*_20261222T070259Z*`.
- Effort levels measured: `effort_low / medium / high` pipelines in `eval/run_retrieval.py` reuse the chat graph's retrieval configs (reports `retrieval_effort_*_20261222T074618Z.json`).
- `LLM_NUM_GPU` and `EMBED_DEVICE` settings added after the GPU memory overcommit finding (see 2026-11-24); config points at ADR-029.
- Security fix from a live smoke run: app containers refuse to start with a weak or default `JWT_SECRET`; a native dev API logs a warning.
- README rewritten (pitch, highlights, architecture diagram, screenshots in `docs/images/`, quick start); PROGRESS and INTERVIEW_NOTES brought up to date.
- Phase 7 results recorded in EVALUATION.md: RAGAS (qwen3:8b judge), latency before and after tuning, the GPU memory experiment, FAISS vs Chroma at 623 and 50k vectors, chunk size. ADR-029 (router summary word, query embedder on the CPU by default, chunk size and k kept) and ADR-030 (local RAGAS judge).
- Query embedder now defaults to the CPU (`EMBED_DEVICE=cpu`): first-token p50 1.9 s on all 80 golden questions, from 6.2 s.
- Eval harness fixed for Phase 8 (`graph_config` takes a thread row; scanned PDFs in the chunk ablation). ARCHITECTURE question flow now follows the graph's node order. README results table filled; screenshots retaken with the GPU free.

- Phase 10: CampusVault bullets in the ELIP-tailored résumé and the portfolio entry (`portfolio-data.md`, `site.js`) now quote only EVALUATION.md numbers; left uncommitted in the résumé repo for Ganesh to review. The general résumé is unchanged (already one full page).

**Next**
- Optional: a short demo recording for the README; a stronger judge (Gemini) for a second RAGAS opinion.

**Blockers / notes**
- The judge is the same model that wrote the answers, so RAGAS scores may be biased upward; this is recorded next to the numbers.
- In the chunk-size ablation two scanned PDFs gave no text in-process (the live ingested stack has them); the size comparison is still like for like.

## 2026-12-22: Phase 9, Docker and CI

**Done**
- One backend image (multi-stage, `uv sync --locked --no-dev`, Tesseract, non-root) for three services: `api`, `worker` and a one-shot `migrate`. Frontend image: built with Node, served by nginx, which proxies `/api` with buffering off for SSE.
- App services sit behind the compose profile `app`, so `docker compose up -d` still starts only the infra. CPU PyTorch by default; `docker-compose.gpu.yml` builds the CUDA variant (ADR-027). `docs/DEPLOY.md` written.
- CI: ruff, isolation tests as a named step, retrieval-eval smoke step, non-integration tests, frontend lint/test/build, Docker build when Docker files change.

**Next**
- Phase 8 merge and the remaining Phase 7 runs.

**Blockers**
- None. The CPU image is slow at reranking, so it is for demos; real use needs the GPU override.

## 2026-12-22: Phase 8, frontend, projects, effort and admin

**Done**
- Design study of Gemini, Claude, ChatGPT and Perplexity; tokens and patterns recorded in `docs/UI_DESIGN.md`.
- React 19 + Vite + strict TypeScript UI: login, streaming chat (SSE over `POST` with `fetch`), send/stop, source chips and citations, "+" drawer with upload and effort slider, inline web permission card, projects, my documents, settings, admin (stats, global documents, users), dark and light themes. Vitest component tests.
- Backend: projects as a third KB scope (`KbScope`, `kb_project_<id>`), project chats and files, project deletion through a worker purge job; per-message effort (low / medium / high) stored in graph state and in the cache key; admin user management (create, disable, reset password) and aggregate-only stats (ADR-025, ADR-028).
- Isolation tests extended to projects.

**Next**
- Measure the effort levels with `run_retrieval` before quoting them.
- Phase 9 merge, README.

**Blockers**
- None.

## 2026-11-24: Phase 7 started, evaluation harnesses

**Done**
- Harnesses: `eval/live_chat.py` (golden questions through the real chat graph with per-stage timings; separate Redis DB, web search stubbed), `eval/run_latency.py` (p50/p95 for cache hit, retrieval, first token, total), `eval/run_ragas.py` (generate answers locally, then judge with RAGAS 0.4; saves per item and resumes), `eval/bench_vector_store.py` (FAISS flat and HNSW vs the Chroma server on the real BGE-M3 vectors), chunk-size pipelines in `run_retrieval`. Eval dependencies in their own uv group, out of the app and CI.
- First latency, vector-store and RAGAS-answer runs (reports in `backend/eval/reports/`).
- Router fix: the latency run sent golden item g-005 (a PPO reporting question) to the summarise route because it shared topic words with a summarise example, so the user got a whole-document summary instead of an answer. Similarity may now choose summarise only when the message also contains a plain summary word. `run_router` now also checks that the golden questions all stay on the question path.
- Found GPU memory overcommit: with the embedder and reranker loaded next to qwen3:8b, Windows paged part of the LLM's GPU memory to system RAM and prompt evaluation slowed sharply.

**Next**
- Settings to fix the LLM's GPU layers and move the query embedder to the CPU; re-run latency.
- RAGAS judging (Gemini key planned at this point).

**Blockers**
- RAGAS judge choice open (Gemini free-tier quota vs a local judge).

## 2026-11-23: Phases 3 to 6, ingestion, retrieval, answering, agent

**Done**
- Ingestion: PyMuPDF, python-docx and Tesseract OCR loaders; structure-aware parent sections and child chunks; BGE-M3 embeddings; per-scope Chroma collections (Chroma as a server, ADR-021) and bm25s indexes; SHA-256 dedupe; KB version bump. Worker embeds on the CPU. Sample corpus ingested by script. Only qwen3:8b kept in Ollama (ADR-022).
- Retrieval: hybrid BM25 + dense, RRF, cross-encoder rerank of the fused top 20, parent expansion. Ablation recorded in EVALUATION.md; pipeline chosen (ADR-023).
- Answering: streaming chat with citations, logistic-regression answerability gate fitted on the golden set, condense only for follow-ups, per-user answer cache with KB-version keys, map-reduce summaries, LangGraph Postgres checkpointer (ADR-024).
- Agent: embedding router with held-out evaluation, PII scrubber, agent step with `web_search` / `list_my_documents` / `summarize_document`, permission flow with `interrupt()` (Always / Once / Deny), audit log, user preferences in the LangGraph Store (ADR-026).
- Projects and effort designed (ADR-025).

**Next**
- Phase 7: RAGAS, latency, FAISS vs Chroma, tuning.

**Blockers**
- About one in five answerable questions is refused by the gate at the chosen cut-off (mostly paraphrases); revisit in Phase 7.

## 2026-11-22 to 2026-11-23: Phases 0 to 2, setup, data, core backend

**Done**
- Phase 0: git repo and GitHub remote (CampusVault), uv with a lockfile (CUDA PyTorch on Windows, CPU on Linux), Docker Compose for Postgres 16, Redis 7 and SearXNG on loopback ports, pydantic settings, content-free logging by field allowlist, health endpoint, CI skeleton. Model benchmark on the RTX 4050: qwen3:8b chosen, embedder and reranker on the GPU (ADR-020).
- Phase 1: synthetic sample corpus generator (every document stamped as a sample, fictional people), golden question set, retrieval metrics and harness, v1-like baseline recorded.
- Phase 2: PostgreSQL schema and Alembic migration; cookie JWT login with Argon2id and rate limiting; documents API with upload validation and the ARQ worker; cross-user isolation tests.
- Commit cadence and Conventional Commits added to CLAUDE.md.

**Next**
- Phase 3 ingestion and Phase 4 retrieval ablation.

**Blockers**
- None.

## 2026-11-21: Design finalised, docs created

**Done**
- Reviewed v1 (`college-ai-assistant`); findings in V1_REVIEW.md. Key point: v1's live path was vector-only; BM25, reranker and the confidence threshold were never wired in; memory was broken; auth was browser-only.
- Agreed product scope with Ganesh: global KB (admin) + private KB (per faculty), strict isolation, local LLM, permissioned web search (Always allow / Allow once / Deny).
- Chose Corrective + Agentic RAG on an Advanced RAG core with a fixed LangGraph workflow (ADR-001, ADR-002).
- Mapped the ELIP AI JD stack onto the design (ARCHITECTURE §4, DECISIONS).
- Created project folder and all docs.

**Next**
- Phase 0: git init, uv, pyproject, docker-compose (Postgres, Redis, SearXNG), config, Ollama update + model benchmark.
- Then Phase 1: research TCET public info, generate sample corpus, golden set, baseline eval.

**Open questions**
- GitHub repo name and visibility (suggested: `college-rag-assistant`, public at the end after a privacy check).
- Ganesh to put a Gemini API key in `.env` himself when RAGAS starts (Phase 7). Claude never reads `.env`.
- No ELIP deadline pressure (confirmed by Ganesh).
