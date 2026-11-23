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
- Ollama 0.21 installed natively (an update is available); only `mistral:7b-instruct` is pulled so far.
- GPU: NVIDIA RTX 4050 Laptop, **6 GB VRAM**; RAM 14 GB. Ollama runs natively for GPU access; Postgres, Redis and SearXNG run in Docker.
- v1 project, reference only, do not modify: `C:\Users\ganesh\OneDrive\Pictures\Desktop\My GITHUB\college-ai-assistant`

## Working with Ganesh

- He must be able to explain every part in an interview. After building a component, explain it briefly in plain words and add Q&A to `docs/INTERVIEW_NOTES.md`.
- Keep answers short and concise. No em dashes or en dashes in prose.
- Ask before destructive operations; keep everything recoverable through git.

## Commands

Fill these in as they come to exist. `uv` is installed with pip into `%APPDATA%\Python\Python312\Scripts` (on the user PATH; open a new terminal if `uv` is not found).

```powershell
# start infra: Postgres on 127.0.0.1:5433 (5432 is taken by a native PG 17), Redis :6379, SearXNG :8080
docker compose up -d
docker compose ps                     # all three should be "healthy"

# backend (run everything below from backend/)
cd backend
uv sync                               # install from uv.lock (CUDA PyTorch on Windows)
uv run uvicorn app.main:create_app --factory --reload    # API on http://127.0.0.1:8000
curl http://127.0.0.1:8000/api/health                    # 200 ok / 503 degraded

# tests and lint
uv run pytest                         # all tests; integration ones need infra + Ollama
uv run pytest -m "not integration"    # what CI runs
uv run ruff check . ; uv run ruff format --check .

# Phase 0 model benchmark (Ollama running); writes eval/reports/bench_models_*.json
uv run python -m eval.bench_models

# run worker            (Phase 2)
# run retrieval eval    (Phase 1)
```

Use `127.0.0.1`, not `localhost`, in URLs: on Windows `localhost` tries IPv6 first and stalls ~2 s per connection to the Docker services.
