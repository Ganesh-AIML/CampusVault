# Kickoff Prompt for the First Development Session

This file hands context over from the planning session (held in the `My Resume` folder on 2026-11-21) to the first development session in this folder. Read it fully, then follow **Your first reply** at the bottom.

---

## 1. Who you're working with

- **Ganesh Singh**: final-year B.Tech in AI & ML at Thakur College of Engineering and Technology (TCET), Mumbai. CGPA 9.74, graduating June 2027.
- **Experience:**
  - **Boomlet Group:** built IntervAI, a voice-first AI interview platform (React, Spring Boot, FastAPI, MongoDB, Deepgram Voice Agent).
  - **LifeRythem:** a React Native IoT app, plus a CNN that classifies stethoscope audio.
  - **S.C.O.P.E.:** led the architecture and backend of a distributed exam platform (Node, PostgreSQL, Redis, Nginx, Docker, Judge0).
- **What he wants:**
  - Turn his old College RAG Assistant into an industry-grade, genuinely useful project.
  - Be able to explain every part of it in interviews.
  - Put only real, measured numbers on his résumé.
- **Style:**
  - Informal English. Keep replies short and concise.
  - No em dashes or en dashes in any prose.
  - He is learning as we build: explain each component in plain words after building it.

## 2. Why this project exists

He is applying on campus to **ELIP AI, Software Engineering Intern**. ELIP builds AI-powered recruitment and job-matching systems. The role, according to the placement notice:

| Responsibility | Meaning |
|---|---|
| AI agents | LLM-powered agents with tool calling and memory |
| Job matching | Retrieval and ranking |
| Semantic search | Across a continuously updated database |
| LLM evaluation | Evaluate and improve AI-generated responses |
| Backend engineering | Develop, deploy and maintain production features |

Stack to prepare (a student-made breakdown, not a verified company list):
- **Languages and backend:** Python, FastAPI, Flask, REST.
- **LLMs and agents:** OpenAI, Gemini, Claude; LangChain, LangGraph, function calling.
- **RAG and search:** embeddings, chunking, retrieval; FAISS, Pinecone, ChromaDB; BM25, semantic and hybrid search.
- **Data and ML:** PostgreSQL, Redis; scikit-learn, ranking, recommendation.
- **Ops and evaluation:** Docker, AWS, CI/CD; RAGAS, Precision, Recall, NDCG.

We use this stack wherever it fits honestly. Deliberate exclusions are recorded in `docs/DECISIONS.md`:
- **Pinecone:** cloud, which breaks the on-premise promise.
- **Flask:** FastAPI already covers it.
- **AWS:** optional demo at the very end.

There is **no deadline pressure**. Quality and understanding matter more than speed.

## 3. History you need to know

- **v1** lives at `C:\Users\ganesh\OneDrive\Pictures\Desktop\My GITHUB\college-ai-assistant` and is read-only. A full review is in `docs/V1_REVIEW.md`. In short:
  - Its live path was **vector search only**. The BM25, reranker and confidence-threshold code existed but was never called.
  - Only Mistral 7B was used. Memory was broken. Login existed only in the browser.
  - The answer cache leaked between users, and uploads were open to path traversal.
- **Overstated résumé:** his résumé and portfolio claimed hybrid search, reranking, a threshold and Llama 3.1 for v1. Those claims are **on hold** until v2 produces real numbers (Phase 10).
- **Facts confirmed in planning:**
  - He did **not** build the LangGraph agent in his ResQ AI hackathon project (a friend did). Never claim it.
  - He has no confirmed experience with OpenAI or Gemini tool calling, or with Pinecone.
- **Rejected idea:** a "Campus Placement Copilot" was considered. Ganesh chose to keep the college assistant.
- **His product requirements:**
  - Faculty don't trust online AI with confidential data, so the LLM must run **locally**.
  - **Two knowledge bases:**
    - **global**: uploaded by the admin, readable by all users' queries;
    - **private**: one per faculty member, readable only by that user's queries.
  - Information from one user must **never** reach another.
  - If the knowledge bases can't answer, the system may **search the web**, but it must first ask permission, the way coding assistants ask before running terminal commands. The three options are **Always allow / Allow once / Deny**.
  - Ganesh asked Claude to **create the dummy college documents itself**, researching public TCET information on the web for realism. They are all marked as samples.

## 4. The agreed design (details in docs)

- **RAG type:** Corrective + Agentic RAG on an Advanced RAG core, built as a **fixed LangGraph workflow**, not a free-roaming ReAct agent (ADR-001, ADR-002).
- **Question flow** (ARCHITECTURE §2):
  1. Redis cache, scoped by user.
  2. Embedding-based router (no LLM call).
  3. Rewrite follow-ups, only when the thread has history.
  4. Parallel hybrid search over Global and Private: BM25 (bm25s) and BGE-M3 dense (Chroma), merged with RRF (k=60), then a cross-encoder rerank and parent-section expansion.
  5. "Answerable?" check: a scikit-learn model on the rerank scores.
  6. If answerable, generate with citations. If not, an agent node uses function calling for `web_search`: scrub PII, check permission (LangGraph `interrupt()`), query SearXNG, rerank, then answer with the result marked as web.
- **Isolation:** separate Chroma collection, BM25 index, cache keys, threads and files per user. Identity comes only from the JWT. An automated isolation test must always pass (SECURITY.md).
- **Stack:**
  - Backend: FastAPI (async, SSE streaming), PostgreSQL with SQLAlchemy 2 and Alembic, Redis with an ARQ worker.
  - AI: LangGraph with the Postgres checkpointer, Ollama as the default LLM via `init_chat_model`, BGE-M3, a BGE reranker, scikit-learn, SearXNG.
  - Frontend: React, Vite, TypeScript.
  - Ops and evaluation: Docker Compose, GitHub Actions, RAGAS.
- **Evaluation:**
  - About 80 test questions: global, private, unanswerable, and isolation probes.
  - Recall@5, Precision@5, MRR, NDCG, RAGAS, false-refusal rate and latency.
  - An ablation: a baseline that mimics v1, then structured chunks, then hybrid, then rerank, then parent expansion.
  - `docs/EVALUATION.md` is the **only** source of numbers.

## 5. Environment

- Windows 11, PowerShell (Git Bash also available).
- Python 3.12.4 through `py`; `python` is not on PATH. `uv` is not installed yet.
- Node 22.19, Git 2.47, Docker 29.8 (Docker Desktop must be running for compose).
- Ollama 0.21 is installed natively, an update is available, and only `mistral:7b-instruct` is pulled.
- **GPU:** RTX 4050 Laptop with **6 GB VRAM**; 14 GB RAM.
  - An 8B LLM at Q4, BGE-M3 and the reranker cannot all fit on the GPU together, so measure where each one runs best (ARCHITECTURE §7).
  - Run Ollama and the API natively in development so they can use the GPU. Run Postgres, Redis and SearXNG in Docker.
- **Related repos (Phase 10 only):**
  - Résumé: `C:\Users\ganesh\OneDrive\Pictures\Desktop\My GITHUB\My Resume\resume\` (gitignored; the AI version is `tailored/ai-engineer.tex`).
  - Portfolio data: `...\My Resume\react-portfolio\src\portfolio-data.md`.
  - Don't touch either before Phase 10.

## 6. How to work

1. Read `CLAUDE.md`, then `docs/PROGRESS.md`, `ROADMAP.md`, `ARCHITECTURE.md`, `DECISIONS.md` and `SECURITY.md` before writing code.
2. Work in small, verified steps. A step is done only when it is in the live path, tested, and actually run (not just written).
3. After each component:
   - give a 3 to 5 line plain-language explanation;
   - add Q&A to `INTERVIEW_NOTES.md`.
4. If a choice isn't covered by an ADR, ask Ganesh or propose one, then record it as a new ADR. Never silently reverse an ADR.
5. At the end of each session:
   - tick `ROADMAP.md`;
   - add a dated entry to `PROGRESS.md`;
   - update `API.md` and `ARCHITECTURE.md` if anything changed.
6. **Git:**
   - `git init` is fine.
   - Commit or push only when Ganesh asks.
   - Ask for the repo name and visibility before creating anything on GitHub (suggested: `college-rag-assistant`, made public only after a privacy check).
7. **Secrets:** never read, print or commit `.env`. Ganesh adds the Gemini key himself when RAGAS starts.
8. **Downloads:**
   - Tell Ganesh before large downloads, such as each 8B model (about 5 GB) and BGE-M3 (about 2.2 GB).
   - Updating Ollama runs a Windows installer, so ask him to run it.

## 7. Phase 0 scope (this session)

From `ROADMAP.md`:
1. Run `git init` and check `.gitignore`.
2. Install `uv`. Create `backend/pyproject.toml` with a minimal set of dependencies. Configure ruff and pytest, and add one passing test.
3. Write `docker-compose.yml`:
   - Postgres 16 and Redis 7, each with a healthcheck and named volume;
   - SearXNG with JSON output enabled in its `settings.yml`.
   - Confirm all three run.
4. Write `app/core/config.py` using pydantic-settings, matching `.env.example`, and logging that never records document text.
5. A `/api/health` endpoint that reports DB, Redis, Ollama and SearXNG status.
6. Ollama:
   - Ganesh updates it.
   - Pull `llama3.1:8b` and `qwen3:8b`, after checking disk space with him.
7. Write `backend/eval/bench_models.py` to measure:
   - tokens per second;
   - tool-calling reliability: about 20 prompts that should trigger a tool, counting valid calls;
   - peak VRAM via `nvidia-smi`;
   - whether the embedder and reranker fit on the GPU alongside the LLM or need the CPU.

   Record the results in `EVALUATION.md` and pick the model with a new ADR.
8. A GitHub Actions workflow that runs ruff and pytest.
9. Fill in the **Commands** section of `CLAUDE.md` and write the `PROGRESS.md` entry.

## Your first reply

Keep it short:
1. A 5 to 8 line summary of your understanding of the project and the rules.
2. The Phase 0 steps you'll take, in order, with anything you need from Ganesh, such as disk space for models, the Ollama update, and Docker Desktop running.
3. Then start step 1.
