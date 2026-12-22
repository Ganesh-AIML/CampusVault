# College RAG Assistant (v2)

A private, local-first AI assistant for college faculty (TCET, Mumbai). It answers from two knowledge bases: a **global** one (uploaded by the admin, readable by everyone) and a **private** one per faculty member (readable only by its owner). When neither has the answer, it can search the web, but only after the user grants permission.

Owner: Ganesh Singh (B.Tech AI & ML, TCET). This is a portfolio project aimed at AI Engineer roles (target: ELIP AI Software Engineering Intern), so the stack follows that JD where it fits honestly.

## Read these first

| Doc | Purpose |
|---|---|
| [docs/PROGRESS.md](docs/PROGRESS.md) | Session log. **Start here** to see where we stopped |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Phases and checklist. Work on the next unchecked item |
| [docs/PRD.md](docs/PRD.md) | What we are building, for whom, with examples |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How it works: flows, components, data model, layout |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Why things are the way they are (ADRs) |
| [docs/API.md](docs/API.md) | REST and streaming contract |
| [docs/SECURITY.md](docs/SECURITY.md) | Privacy and isolation invariants, threat model |
| [docs/EVALUATION.md](docs/EVALUATION.md) | Metrics, method, and the only source of real numbers |
| [docs/TEST_DATA.md](docs/TEST_DATA.md) | Synthetic sample corpus and golden question set |
| [docs/INTERVIEW_NOTES.md](docs/INTERVIEW_NOTES.md) | Plain-language explanations for interviews |
| [docs/V1_REVIEW.md](docs/V1_REVIEW.md) | What was wrong with v1 and what we carry over |
| [docs/UI_DESIGN.md](docs/UI_DESIGN.md) | Frontend design study, chosen elements and tokens |

## Session workflow

1. Read the latest entry in `docs/PROGRESS.md` and the current phase in `docs/ROADMAP.md`.
2. Work on the next unchecked roadmap item. Keep scope tight.
3. At the end of a session or milestone:
   - tick the items in `ROADMAP.md`;
   - add a `PROGRESS.md` entry (date, done, next, blockers);
   - add an ADR to `DECISIONS.md` for any new or changed decision (do not silently reverse an existing ADR);
   - update `API.md` / `ARCHITECTURE.md` if a contract or flow changed;
   - add Q&A to `INTERVIEW_NOTES.md` for each new concept.
4. Git (standing permission from Ganesh, 2026-11-23):
   - Commit after every finished feature, function or stable piece of work. Stable means ruff is clean and the relevant tests pass. One logical change per commit, with a clear message.
   - Push to `origin main` after every 3 commits, and at the end of a session if unpushed commits remain.
   - Remote: https://github.com/Ganesh-AIML/CampusVault.git
   - Never commit failing or half-done work, `.env`, data, model files or secrets. Never force-push or rewrite pushed history without asking.
   - Message format (Conventional Commits):
     ```
     <type>[optional scope]: <description>

     [optional body]

     [optional footer(s)]
     ```
     Types: `feat`, `fix`, `docs`, `test`, `refactor`, `perf`, `build`, `ci`, `chore`. Scope is the area, e.g. `auth`, `db`, `eval`, `corpus`, `infra`. Description in the imperative, lower case, no full stop. Example: `feat(auth): add cookie JWT login with Argon2id`.

## Non-negotiable rules

**Privacy**
- Private documents, chat content and memory never leave the machine. At runtime the only outbound data is a web search query the user approved, after PII scrubbing.
- Cloud LLM providers (OpenAI, Gemini, Claude) may only process the synthetic sample corpus (e.g. as the evaluation judge). Never private or real data.
- Never read, print or commit `.env` files, API keys or tokens.

**Isolation**
- User identity comes only from the verified JWT. Never trust a user or session id from the request body or query string.
- Every retrieval, cache key, memory thread and file path is scoped by `user_id`. Private chunks live in a per-user Chroma collection and a per-user BM25 index.
- The admin cannot read faculty private documents or chats. Admin stats are aggregate counts only.
- `tests/test_isolation.py` must pass before anything is considered done.

**Honesty**
- Never invent metrics. Any number used in the README, résumé or portfolio must come from a script in `backend/eval/` and be recorded in `docs/EVALUATION.md` with the date and config.
- A component counts as done only when it is wired into the live request path and covered by a test. (v1 had BM25 and reranker code that was never called.)

**Sample data**
- Every corpus document is synthetic and stamped "Sample: not an official TCET document". Use fictional people only; no real student data.

## Environment (Windows 11 laptop)

- Shell: PowerShell (Git Bash also available).
- Python 3.12.4 via the `py` launcher; `python` is not on PATH. Plan: use `uv` (install in Phase 0).
- Node 22.19, Git 2.47, Docker 29.8 (Docker Desktop).
- Ollama 0.40.17 installed natively; only `qwen3:8b` is pulled (ADR-020, ADR-022).
- GPU: NVIDIA RTX 4050 Laptop, **6 GB VRAM**; RAM 14 GB. Ollama runs natively for GPU access; Postgres, Redis and SearXNG run in Docker.
- v1 project, reference only, do not modify: `C:\Users\ganesh\OneDrive\Pictures\Desktop\My GITHUB\college-ai-assistant`

## Working with Ganesh

- He must be able to explain every part in an interview. After building a component, explain it briefly in plain words and add Q&A to `docs/INTERVIEW_NOTES.md`.
- Keep answers short and concise. No em dashes or en dashes in prose.
- Ask before destructive operations; keep everything recoverable through git.

## Commands

Fill these in as they come to exist. `uv` is installed with pip into `%APPDATA%\Python\Python312\Scripts` (on the user PATH; open a new terminal if `uv` is not found).

```powershell
# start infra: Postgres 127.0.0.1:5433 (5432 is a native PG 17), Redis :6379, SearXNG :8080, Chroma :8001
docker compose up -d
docker compose ps                     # all four should be "healthy"

# full stack in Docker (profile "app"; Linux GPU host or demo; see docs/DEPLOY.md)
docker compose --profile app build
docker compose --profile app run --rm migrate          # alembic upgrade head, one-shot
docker compose --profile app up -d                     # api :8000, worker, web :3000
docker compose --profile app exec api python -m scripts.seed_users
docker compose -f docker-compose.yml -f docker-compose.gpu.yml --profile app up -d   # NVIDIA GPU

# backend (run everything below from backend/)
cd backend
uv sync                               # install from uv.lock (CUDA PyTorch on Windows)
uv run alembic upgrade head          # apply DB migrations
# API on http://127.0.0.1:8000; the selector loop is required on Windows (psycopg, ADR-024)
uv run uvicorn app.main:create_app --factory --loop asyncio:SelectorEventLoop --reload
uv run arq app.worker.WorkerSettings  # ingestion worker (second terminal)
curl http://127.0.0.1:8000/api/health                    # 200 ok / 503 degraded

# tests and lint
uv run pytest                         # all tests; integration ones need infra + Ollama
uv run pytest -m "not integration"    # what CI runs
uv run ruff check . ; uv run ruff format --check .

# Phase 0 model benchmark (Ollama running); writes eval/reports/bench_models_*.json
uv run python -m eval.bench_models

# sample data: render corpus, then seed users + ingest it (prints new seed passwords once)
uv run python -m scripts.generate_sample_docs
uv run python -m scripts.ingest_sample
uv run python -m scripts.seed_users --reset-passwords   # new dev passwords, printed once

# evaluation (stack up, corpus ingested; GPU free of other model processes)
uv run python -m eval.build_golden --check
uv run python -m eval.run_retrieval --pipeline baseline full
uv run python -m eval.run_gate        # refits app/retrieval/gate.json

# frontend (run from frontend/; backend on :8000 for dev)
cd frontend
npm ci                                # exact versions from package-lock.json
npm run dev                           # http://127.0.0.1:5173, proxies /api to :8000
npm run build ; npm run lint ; npm run test
```

Use `127.0.0.1`, not `localhost`, in URLs: on Windows `localhost` tries IPv6 first and stalls ~2 s per connection to the Docker services.
