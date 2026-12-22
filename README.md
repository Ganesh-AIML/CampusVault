# CampusVault: College RAG Assistant

A private, local-first AI assistant for college faculty. It runs a local LLM (qwen3:8b through Ollama) on the college's own machine and answers from two kinds of knowledge base: a **global** one that the admin fills with college documents, and a **private** one per faculty member that only its owner can read. Every answer cites the document and page. When the documents do not contain the answer, the assistant can search the web, but only after the user has seen the exact, PII-scrubbed query and approved it. Built as a portfolio project for AI Engineer roles, with every claim backed by an evaluation script.

> **Status:** feature complete (Phases 0 to 9: backend, retrieval, agent, frontend, Docker and CI). Evaluation write-up and portfolio material are in progress. See [docs/ROADMAP.md](docs/ROADMAP.md) and [docs/PROGRESS.md](docs/PROGRESS.md).

## Highlights

- **Hybrid retrieval:** BM25 (bm25s) and dense search (BGE-M3 in Chroma) run over the global and the caller's own knowledge bases, are fused with Reciprocal Rank Fusion, reranked with a cross-encoder (bge-reranker-v2-m3) and expanded to whole parent sections before the LLM reads them.
- **Answerability gate:** a scikit-learn logistic regression on reranker features decides in milliseconds whether the documents can answer, so the model refuses instead of guessing. No extra LLM call.
- **LangGraph agent:** a fixed graph (condense, route, cache, retrieve, gate, generate) with a small agent step that picks one tool by function calling: `web_search`, `summarize_document` or `list_my_documents`.
- **Permissioned web search:** the proposed query is PII-scrubbed, then LangGraph `interrupt()` pauses the run and the user chooses **Always allow**, **Allow once** or **Deny**. Every outcome is audited. SearXNG is self-hosted.
- **Strict per-user isolation:** identity only from the JWT cookie; a separate Chroma collection, BM25 index, cache key and thread history per user. **Projects** add a third, equally isolated scope for a project's own files. The admin sees aggregate counts only. Covered by `tests/test_isolation.py`, which runs as its own CI step.
- **Effort levels:** Low, Medium or High per message changes how many candidates are reranked, how many passages the LLM reads and how long the answer is.
- **Answer cache:** Redis, keyed by user, standalone question, knowledge-base versions, model, prompt version and effort, so any upload or delete invalidates old answers without scanning.
- **Evaluation first:** golden question set, retrieval ablation, gate and router evaluation, RAGAS, latency and a FAISS vs Chroma benchmark. All numbers live in [docs/EVALUATION.md](docs/EVALUATION.md) with the date, config and script.

## Architecture

```mermaid
flowchart LR
    UI["Browser<br/>React + Vite + TS"] -- "REST + SSE stream<br/>(JWT cookie)" --> API["FastAPI"]

    subgraph Graph["LangGraph chat graph"]
        direction TB
        Cond["Condense follow-up"] --> Route["Embedding router"]
        Route --> Cache{"Answer cache"}
        Cache -- miss --> Ret["Hybrid retrieve<br/>BM25 + BGE-M3, RRF,<br/>rerank, parent expansion"]
        Ret --> Gate{"Answerability gate"}
        Gate -- answerable --> Gen["Generate with citations"]
        Gate -- not answerable --> Agent["Agent: pick a tool"]
        Agent --> Perm["Web permission<br/>PII scrub + interrupt()"]
        Perm -- approved --> WebAns["Answer from web snippets"]
    end

    API --> Graph
    API -- "upload jobs" --> Redis[("Redis<br/>cache, queue, rate limit")]
    Redis --> Worker["ARQ ingestion worker<br/>parse, OCR, chunk, embed"]

    Graph --> PG[("PostgreSQL<br/>users, docs, threads,<br/>checkpoints, audit")]
    Graph --> Redis
    Ret --> Chroma[("Chroma<br/>one collection per scope")]
    Ret --> BM25[("BM25 files<br/>one index per scope")]
    Gen --> Ollama["Ollama qwen3:8b<br/>(native, GPU)"]
    WebAns --> Ollama
    Agent --> Ollama
    Perm --> SearX["SearXNG<br/>(self-hosted)"]
    Worker --> Chroma
    Worker --> BM25
    Worker --> PG
```

Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (flows, data model, isolation table) and [docs/DECISIONS.md](docs/DECISIONS.md) (why each choice was made).

## Screenshots

| | |
|---|---|
| ![Home screen](docs/images/01-home.png) | ![Answer with sources](docs/images/02-answer-with-sources.png) |
| Empty chat with suggested questions and the project sidebar. | A streamed answer with numbered citations and source chips. |
| ![Plus drawer with effort slider](docs/images/03-plus-drawer-effort.png) | ![Web permission card](docs/images/04-web-permission.png) |
| The "+" drawer: upload a file or pick Low / Medium / High effort. | The web permission card shows the exact scrubbed query: Always allow, Allow once or Deny. |
| ![Project page](docs/images/05-project.png) | ![My documents, light theme](docs/images/06-documents-light.png) |
| A project groups its own chats and files in a separate knowledge base. | My documents with ingestion status, in the light theme. |
| ![Admin stats](docs/images/07-admin-stats.png) | |
| Admin stats: aggregate counts only, no text or file names. | |

## Results

Measured on the synthetic sample corpus (35 documents, 80 golden questions) on an RTX 4050 laptop GPU with 6 GB, using qwen3:8b. Numbers below are copied from docs/EVALUATION.md.

| What | Result |
|---|---|
| Retrieval, Recall@5 / MRR@10 | 0.792 / 0.782 (v1-like dense baseline) → **0.883 / 0.915** (hybrid + rerank + parent expansion) |
| Answerability gate | precision 0.979, false-answer rate 0.050 (logistic regression on rerank features) |
| RAGAS (50 answered questions, judged by local qwen3:8b) | faithfulness 0.893, answer relevancy 0.895, context precision 0.925, context recall 0.970 |
| Latency, p50 | cache hit 206 ms, retrieval 550 ms, first token **1.9 s** (6.2 s before GPU memory tuning) |
| Router | 0.969 accuracy on 32 held-out messages |
| Isolation | 0 cross-user leaks in every retrieval run (80 questions each, incl. 8 probes on another user's private documents); project isolation tested in `tests/test_isolation.py` |

The RAGAS judge is the same model that wrote the answers, so those scores lean optimistic; they are best read as a baseline for comparing settings.

Every number, with its date, config and producing script, is in [docs/EVALUATION.md](docs/EVALUATION.md).

## Quick start (Windows, native dev)

Needs Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 22, Docker Desktop and [Ollama](https://ollama.com/) with an NVIDIA GPU (developed on an RTX 4050 with 6 GB). Use `127.0.0.1`, not `localhost`, in URLs on Windows.

```powershell
# 0. config: copy .env.example to .env in the repo root and set JWT_SECRET (never commit .env)

# 1. local LLM
ollama pull qwen3:8b

# 2. infra: Postgres 127.0.0.1:5433, Redis :6379, SearXNG :8080, Chroma :8001
docker compose up -d
docker compose ps                     # all four should be "healthy"

# 3. backend (from backend/)
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:create_app --factory --loop asyncio:SelectorEventLoop --reload
uv run arq app.worker.WorkerSettings  # ingestion worker, in a second terminal
curl http://127.0.0.1:8000/api/health # 200 ok / 503 degraded

# 4. sample data (synthetic corpus, fictional users; passwords are printed once)
uv run python -m scripts.generate_sample_docs
uv run python -m scripts.ingest_sample
uv run python -m scripts.seed_users --reset-passwords

# 5. frontend (from frontend/), then open http://127.0.0.1:5173
cd ../frontend
npm ci
npm run dev
```

The selector event loop flag is needed on Windows because psycopg cannot use the default Proactor loop (ADR-024).

Tests and lint (from `backend/`): `uv run pytest -m "not integration"` (what CI runs), `uv run pytest` (needs the stack and Ollama), `uv run ruff check .`. Evaluation commands are in [CLAUDE.md](CLAUDE.md) and [docs/EVALUATION.md](docs/EVALUATION.md).

### Run everything in Docker

`docker compose --profile app up -d` adds the API, worker and web (nginx) containers next to the infra; Ollama stays on the host. Build, migrate, GPU override and sample-data steps are in [docs/DEPLOY.md](docs/DEPLOY.md).

## Stack

Python 3.12, FastAPI, LangGraph, LangChain, Ollama (qwen3:8b), ChromaDB, bm25s, sentence-transformers (BGE-M3, bge-reranker-v2-m3), scikit-learn, PostgreSQL, Redis + ARQ, SearXNG, Tesseract OCR, React + Vite + TypeScript, RAGAS, FAISS (benchmark only), Docker Compose, GitHub Actions, uv.

## Documentation

| Doc | What's in it |
|---|---|
| [PRD](docs/PRD.md) | Problem, users, features, examples |
| [Architecture](docs/ARCHITECTURE.md) | Flows, components, data model, isolation |
| [Decisions](docs/DECISIONS.md) | Architecture decision records |
| [API](docs/API.md) | Endpoints and streaming events |
| [Security](docs/SECURITY.md) | Privacy and isolation invariants, threat model |
| [Evaluation](docs/EVALUATION.md) | Method and results (the only source of numbers) |
| [Test data](docs/TEST_DATA.md) | Synthetic corpus and golden questions |
| [Deploy](docs/DEPLOY.md) | Running the full stack in Docker, GPU override |
| [UI design](docs/UI_DESIGN.md) | Design study, tokens, accessibility |
| [Progress](docs/PROGRESS.md) | Session log |

---

All bundled documents are synthetic samples and are **not official TCET documents**. All people in them are fictional.
