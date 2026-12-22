# Architecture

## 1. RAG type

**Corrective + Agentic RAG on an Advanced RAG retrieval core**, implemented as a fixed **LangGraph** workflow.

| Type | Used? | Role here |
|---|---|---|
| Naive RAG | Replaced | v1 design: one vector search, then answer |
| Advanced RAG | ✅ core | Query rewriting, hybrid search, fusion, reranking, parent expansion |
| Corrective RAG | ✅ | Grade retrieval; if weak, fall back to (permissioned) web search |
| Agentic RAG | ✅ limited | LLM function calling for `web_search`, `summarize_document`, `list_my_documents` |
| Self-RAG, GraphRAG | ❌ | Need special models or large LLMs; too slow locally (ADR-001) |
| HyDE, multi-query | ❌ for now | Extra LLM call per query; try only if eval shows low recall |

## 2. Question flow

Node order as wired in `backend/app/agent/graph.py` (LangGraph `StateGraph`).

```
Question (+ JWT → user_id; thread row → project_id; effort low/medium/high)
  │
① Condense (LLM, only if the thread has history) → standalone question
  │
② Router (embedding similarity, no LLM)
     remember   ──► save preference (Postgres Store) ──► reply
     small_talk ──► direct LLM reply
     summarise  ──► map-reduce over one document (needs a summary word, ADR-029)
  │ question
③ Cache lookup (Redis)                         hit ──► cached answer
  │ miss                                       key = user_id + normalised query + model
  │                                                  + readable KB versions + prefs + effort + prompt version
④ Hybrid retrieval over the readable scopes:
     Global KB ∥ Private KB(user_id) ∥ Project KB (if the chat is in a project)
       × BM25 (bm25s) ∥ Dense (BGE-M3 → Chroma)
     → Reciprocal Rank Fusion (k=60) → top 20 (40 at high effort)
     → Cross-encoder rerank → top 3 / 5 / 8 by effort → expand to parent sections
   + Answerability gate (logistic regression on rerank features)
  ├─ answerable ──► ⑤ Generate (local LLM, cites [KB, doc, page]) ──► stream
  │                   (a held-back refusal goes to the agent instead)
  └─ not answerable
        │
      ⑥ Agent node (LLM + tools, function calling)
        ├─ list_my_documents  → list the readable documents
        ├─ summarize_document → ② summarise
        ├─ web_search(query)  → PII scrub → permission check
        │     admin switch off → refuse
        │     user mode=always → search
        │     user mode=ask    → interrupt() → client shows
        │                        [Always allow] [Allow once] [Deny]
        │   allowed → SearXNG snippets → local rerank → web answer [Web]
        │   denied  → refuse
        └─ no tool → "I couldn't find this in your documents."
  │
⑦ Finalize: message + sources (Postgres), checkpoint (LangGraph), cache (not for web answers),
        query log (no content)
```

## 3. Ingestion flow

```
Upload (admin → global, faculty → private)
  → validate (type sniff, size ≤ 25 MB, safe stored name = uuid)
  → documents row (status=queued) → enqueue ARQ job (Redis) → 202 Accepted
Worker:
  → load: PyMuPDF (PDF) | python-docx (DOCX) | Tesseract OCR (image-only pages)
  → SHA-256 dedupe within the scope
  → clean → structure-aware chunking:
        parent = section (by headings / layout), child = ~300-token chunks with overlap
  → embed children in batches (BGE-M3)
  → write: Chroma collection (kb_global | kb_user_<id> | kb_project_<id>), bm25s index for the scope,
           sections table (parents) in Postgres
  → bump KB version for the scope (invalidates cache keys) → status=ready
```
Delete/replace reverses the writes for that document and bumps the version.

## 4. Components

| Layer | Choice | Notes |
|---|---|---|
| API | FastAPI (async), SSE streaming | Pydantic v2 schemas |
| Auth | JWT in httpOnly cookie, Argon2 password hashes | Roles: `admin`, `faculty` |
| App DB | PostgreSQL + SQLAlchemy 2 (async) + Alembic | Users, documents, sections, threads, messages, settings, audit |
| Agent | LangGraph `StateGraph`, `interrupt()` for permission | Checkpointer: `langgraph-checkpoint-postgres` |
| Long-term memory | LangGraph Store (Postgres), namespace `("user", id)` | Small user preferences only |
| LLM | `init_chat_model` provider switch; default **Ollama** | Candidates: `llama3.1:8b`, `qwen3:8b` (chosen by benchmark, Phase 0) |
| Embeddings | BGE-M3 (sentence-transformers) | Loaded once (model registry) |
| Reranker | BGE reranker (`bge-reranker-v2-m3` vs `-base`, benchmarked) | Loaded once |
| Vector store | ChromaDB (persistent), one collection per scope | FAISS implemented behind the same interface for benchmarking |
| Keyword index | bm25s, one persisted index per scope | Rebuilt on write, never on read |
| Gate | scikit-learn logistic regression on rerank features | Starts as a tuned threshold |
| Router | Embedding similarity to labelled example utterances | No LLM call |
| Cache / queue / rate limit | Redis (+ ARQ worker) | |
| Web search | SearXNG (self-hosted, Docker) JSON API | |
| Frontend | React + Vite + TypeScript | Login, chat, documents, settings, admin |
| Eval | Custom retrieval metrics (sklearn `ndcg_score`), RAGAS | `backend/eval/` |
| Ops | Docker Compose, GitHub Actions (ruff, pytest, isolation test) | |

## 5. Isolation model

| Data | Global scope | Private scope | Project scope (ADR-025) |
|---|---|---|---|
| Files | `data/uploads/global/` | `data/uploads/users/<user_id>/` | `data/uploads/projects/<project_id>/` |
| Vectors | Chroma `kb_global` | Chroma `kb_user_<user hex>` | Chroma `kb_project_<project hex>` |
| Keyword index | `data/bm25/kb_global/` | `data/bm25/kb_user_<user hex>/` | `data/bm25/kb_project_<project hex>/` |
| Sections | `sections` rows with `owner_id = NULL` | `owner_id = user_id` | `owner_id = user_id` (document has `project_id`) |
| KB version | `global` | `user:<id>` | `project:<id>` |
| Cache | key includes `user_id` always | same | same, plus the project's KB version |
| Memory | thread rows owned by `user_id`; ownership checked before resume | same | same; thread has `project_id` |

The retriever receives an `AuthUser` object, never a raw id, and can only open `global` plus that user's own scope, plus the project scope when the chat's thread (owned by the user) belongs to one of their projects. Scopes are modelled by `app/retrieval/scope.py` (`KbScope`); the same rule filters documents in SQL (`services/kb.readable_documents`). See SECURITY.md.

## 6. Data model (PostgreSQL)

```
users            id uuid PK, email unique, name, password_hash, role, is_active, created_at
user_settings    user_id PK/FK, web_search_mode ('ask'|'always'), updated_at
app_settings     key PK, value jsonb                     -- e.g. web_search_enabled
projects         id uuid PK, owner_id FK users, name, created_at, updated_at
documents        id uuid PK, owner_id FK NULL (NULL = global), project_id FK projects NULL,
                 scope ('global'|'private'|'project'), filename, stored_name, mime, sha256,
                 pages, status, error, chunk_count, created_at, updated_at
                 -- unique (owner_id, project_id, sha256), NULLs not distinct: one copy per KB
sections         id uuid PK, document_id FK, owner_id NULL, heading, page_start, page_end, text
kb_versions      scope_key PK ('global' | 'user:<id>' | 'project:<id>'), version int
threads          id uuid PK, user_id FK, project_id FK projects NULL, title, created_at,
                 updated_at
messages         id uuid PK, thread_id FK, role, content, sources jsonb, route,
                 latency_ms, created_at
web_search_audit id, user_id FK, query_sent, decision, created_at   -- what left the machine
query_log        id, user_id FK, route, cache_hit, answerable, latency_ms, created_at  -- no text
(+ LangGraph checkpoint and store tables, managed by the library)
```

Chroma child-chunk metadata: `document_id, section_id, page, heading, scope, chunk_index`.

## 7. Hardware budget (RTX 4050, 6 GB VRAM)

| Component | Approx. memory | Placement (to confirm by benchmark) |
|---|---|---|
| 8B LLM, Q4_K_M | ~5 GB VRAM | GPU (Ollama) |
| BGE-M3 (fp16) | ~1.1 GB | CPU or GPU |
| BGE reranker | ~0.5 to 1.1 GB | CPU or GPU |
| Context | `num_ctx` 8K (try 16K) | KV cache shares VRAM with the LLM |

All three do not fit on the GPU together, so Phase 0 benchmarks placement. "Large context" is delivered through retrieval, parent expansion, history summarisation and map-reduce summaries, not a huge window.

## 8. Project layout (target)

```
college-rag-assistant/
├─ CLAUDE.md  README.md  .env.example  .gitignore  docker-compose.yml
├─ .github/workflows/ci.yml   ruff + pytest (not integration)
├─ infra/searxng/settings.yml SearXNG overrides (JSON output on, limiter off)
├─ docs/
├─ backend/
│  ├─ pyproject.toml
│  ├─ app/
│  │  ├─ main.py
│  │  ├─ core/        config.py  security.py  logging.py  deps.py
│  │  ├─ db/          models.py  session.py  migrations/
│  │  ├─ api/         auth.py  chat.py  documents.py  admin.py  settings.py  health.py
│  │  ├─ ingestion/   loaders.py  chunking.py  pipeline.py  worker.py
│  │  ├─ retrieval/   dense.py  sparse.py  fusion.py  rerank.py  gate.py  retriever.py  stores/
│  │  ├─ agent/       graph.py  nodes.py  tools.py  router.py  prompts.py  pii.py
│  │  ├─ llm/         provider.py
│  │  ├─ cache/       answer_cache.py
│  │  └─ ml/          registry.py   (embedder + reranker singletons)
│  ├─ eval/           datasets/  metrics.py  run_retrieval.py  run_ragas.py  bench_models.py  reports/
│  ├─ scripts/        generate_sample_docs.py  seed_users.py  ingest_sample.py  (run: uv run python -m scripts.<name>)
│  └─ tests/          unit/  integration/  test_isolation.py
├─ frontend/          React + Vite + TS
├─ corpus/            synthetic sample docs as Markdown (facts.md, global/, private/<owner>/)
└─ data/              (gitignored) sample_corpus/  uploads/  chroma/  bm25/
```

## 9. Dev runtime (Phase 0)

| Process | Where | Address | Notes |
|---|---|---|---|
| API (FastAPI, uvicorn) | native | `127.0.0.1:8000` | `create_app()` factory; lifespan creates the DB engine, Redis client and HTTP client once |
| Ollama | native (GPU) | `127.0.0.1:11434` | |
| PostgreSQL 16 | Docker | `127.0.0.1:5433` | 5433 because a native PostgreSQL 17 service owns 5432 on this laptop |
| Redis 7 | Docker | `127.0.0.1:6379` | append-only file on, so queued jobs survive restarts |
| SearXNG | Docker | `127.0.0.1:8080` | image pinned; JSON format enabled in `infra/searxng/settings.yml` |

All container ports bind to `127.0.0.1` only (ADR-017). `GET /api/health` checks all four in parallel (2 s timeout each) and returns 503 if any fails, including "Ollama is up but the configured model is not pulled".
