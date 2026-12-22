# Architecture Decision Records

Format: Status · Decision · Why · Consequences. Do not edit an accepted ADR to reverse it; add a new ADR that supersedes it.

---

## ADR-001: Corrective + Agentic RAG on an Advanced RAG core
- **Status:** Accepted (2026-11-21)
- **Decision:** Hybrid retrieval with reranking as the core; grade retrieval and fall back to web search (Corrective); use function calling for a few tools (Agentic). Skip Self-RAG, GraphRAG, HyDE, multi-query for now.
- **Why:** Matches the requirements exactly (KB first, web when needed). Self-RAG needs a specially trained model; GraphRAG needs a large LLM to build the graph; HyDE and multi-query add an LLM call per question on slow local hardware.
- **Consequences:** Retrieval quality carries most of the weight, so evaluation of retrieval is mandatory.

## ADR-002: Fixed LangGraph workflow, not a free ReAct agent
- **Status:** Accepted (2026-11-21)
- **Decision:** A `StateGraph` with fixed nodes. The LLM decides only inside the agent node (which tool, with what arguments).
- **Why:** 7 to 8B local models are unreliable in open-ended tool loops. A fixed graph is faster, predictable and testable node by node.
- **Consequences:** Adding a capability means adding a node or tool explicitly.

## ADR-003: Local-first LLM through Ollama, switchable provider
- **Status:** Accepted (2026-11-21)
- **Decision:** `init_chat_model` with Ollama as default. OpenAI, Gemini and Claude are configurable but only allowed on the synthetic sample corpus (e.g. as the RAGAS judge).
- **Why:** The product promise is that confidential data never leaves the machine.
- **Consequences:** Answer quality is bounded by an 8B model; retrieval and prompting must compensate.

## ADR-004: Isolation by separate stores per user, not metadata filters
- **Status:** Accepted (2026-11-21)
- **Decision:** One Chroma collection and one BM25 index per user, plus one global scope. The retriever accepts an `AuthUser`, never a raw id.
- **Why:** With a shared collection, one forgotten `where` filter leaks data. Separate stores make a leak require opening the wrong store by name, which the API cannot express.
- **Consequences:** More collections to manage; a per-user index rebuild is small and cheap.

## ADR-005: Reciprocal Rank Fusion for hybrid search
- **Status:** Accepted (2026-11-21)
- **Decision:** Fuse BM25 and dense rankings with RRF (k = 60), then rerank with a cross-encoder.
- **Why:** BM25 and cosine scores are on different scales; RRF uses ranks only, needs no tuning and is robust.
- **Consequences:** Weighted fusion can be compared in the ablation if needed.

## ADR-006: Answerability gate from reranker features, not an LLM grader
- **Status:** Accepted (2026-11-21)
- **Decision:** Start with a threshold on the top rerank score; then train a scikit-learn logistic regression on features (top-1 score, top-1 minus top-2 gap, mean of top-3, BM25/dense overlap) using the golden set's answerable/unanswerable labels.
- **Why:** Milliseconds instead of an extra LLM call; deterministic; measurable.
- **Consequences:** Needs unanswerable questions in the golden set.

## ADR-007: Embedding-based router instead of an LLM router
- **Status:** Accepted (2026-11-21)
- **Decision:** Compare the query embedding with labelled example utterances for `question`, `summarise`, `small_talk`; default to `question` when unsure.
- **Why:** Saves an LLM call per question; BGE-M3 is already loaded.

## ADR-008: Permissioned web search through SearXNG
- **Status:** Accepted (2026-11-21)
- **Decision:** Self-hosted SearXNG. The agent proposes a query via function calling; a PII scrubber cleans it; LangGraph `interrupt()` asks the user: Always allow / Allow once / Deny. Admin can disable web search globally. Every sent query is logged in `web_search_audit`.
- **Why:** Web search is the only place data leaves the machine, so the user must see and approve it, like terminal-command approval in coding assistants.

## ADR-009: No Pinecone; FAISS only as a benchmark
- **Status:** Accepted (2026-11-21)
- **Decision:** ChromaDB is the production store. FAISS is implemented behind the same interface to compare latency. Pinecone is not used.
- **Why:** Pinecone is a cloud service and breaks the on-premise promise.

## ADR-010: PostgreSQL for app data, Redis for cache, queue and rate limits
- **Status:** Accepted (2026-11-21)
- **Why:** Postgres also hosts the LangGraph checkpointer and store; Redis serves the answer cache, ARQ job queue and rate limiting.

## ADR-011: bm25s for keyword search
- **Status:** Accepted (2026-11-21)
- **Decision:** Persist one bm25s index per scope; rebuild it on ingestion or deletion, never at query time.
- **Why:** v1 rebuilt BM25 over the whole collection on every query. bm25s is fast and supports save/load.

## ADR-012: Background ingestion with ARQ
- **Status:** Accepted (2026-11-21)
- **Why:** Uploads must not block chat. ARQ is asyncio-based and runs on Windows (RQ needs `fork`, Celery on Windows is awkward).

## ADR-013: React + Vite + TypeScript frontend
- **Status:** Accepted (2026-11-21)
- **Why:** Streaming, permission modal and citations are easier to build cleanly than in v1's vanilla JS; Ganesh already works in React.

## ADR-014: Python 3.12 with uv
- **Status:** Accepted (2026-11-21)
- **Why:** Fast installs and a lockfile for reproducible CI.

## ADR-015: Synthetic sample corpus
- **Status:** Accepted (2026-11-21)
- **Decision:** Generate realistic TCET-style documents from public information, each stamped "Sample: not an official TCET document", with fictional people.
- **Why:** No real confidential data in the repo; evaluation needs a known corpus with known answers.

## ADR-016: Clean rewrite in a new folder
- **Status:** Accepted (2026-11-21)
- **Decision:** v2 lives in `C:\Users\ganesh\Desktop\college-rag-assistant`. v1 stays untouched as a reference.
- **Why:** v1's core paths need rewriting (see V1_REVIEW.md); a clean structure is faster than patching.

## ADR-017: Dev services bind to loopback; Docker Postgres on host port 5433
- **Status:** Accepted (2026-11-21)
- **Decision:** Every container port in `docker-compose.yml` is published on `127.0.0.1` only. Postgres uses host port 5433. Clients use `127.0.0.1`, not `localhost`.
- **Why:** Postgres and Redis run with dev passwords (or none); on a college LAN, `0.0.0.0` would expose them to every machine. Port 5432 is already used by a native PostgreSQL 17 service on this laptop. On Windows, `localhost` resolves to IPv6 `::1` first and each refused attempt stalls about 2 s before falling back to IPv4 (measured: health checks timed out at 2 s via `localhost`, 13 to 75 ms via `127.0.0.1`).
- **Consequences:** `.env.example` and config defaults use `127.0.0.1:5433`. Remote access, if ever needed, goes through the API, never directly to the stores.

## ADR-018: Content-free logging enforced by a field allowlist
- **Status:** Accepted (2026-11-21)
- **Decision:** App code logs through `log_event(logger, "event.name", **fields)`. Only field names on `SAFE_FIELDS` (ids, counts, timings, labels, status codes) are written; other fields are dropped and only their names are recorded. App loggers never interpolate `%s` args. Exceptions outside dev are logged by type only. `httpx`/`httpcore` loggers are raised to WARNING because they print full request URLs, which would include SearXNG search queries.
- **Why:** SECURITY.md I7 says logs contain no questions, answers or document text. A denylist ("redact fields named question") fails open when someone invents a new field name; an allowlist fails closed.
- **Consequences:** A new safe field must be added to `SAFE_FIELDS` deliberately. Tests in `tests/test_logging.py` plant a secret phrase and assert it never appears.

## ADR-019: PyTorch from the CUDA index on Windows, CPU index on Linux
- **Status:** Accepted (2026-11-21)
- **Decision:** `torch` comes from `download.pytorch.org/whl/cu130` on Windows (RTX 4050, driver 610.91 supports CUDA 13) and from the CPU index on Linux, configured with `[tool.uv.sources]` markers. One `uv.lock` covers both.
- **Why:** PyPI's Windows wheel is CPU-only, so the GPU would be unused. GitHub Actions has no GPU, and the CPU wheel is far smaller to download in CI.
- **Consequences:** Phase 9's Linux Docker image for the API runs embeddings on CPU unless a CUDA base image is chosen then.

## ADR-020: qwen3:8b (thinking off) as the default LLM; embedder and reranker on the GPU
- **Status:** Accepted (2026-11-23)
- **Decision:** Default `LLM_MODEL=qwen3:8b`, called with `think=false`. BGE-M3 and bge-reranker-v2-m3 load on the GPU in fp16 next to it. `llama3.1:8b` stays pulled as the fallback.
- **Why (EVALUATION.md, Phase 0 table):** qwen3:8b was the more reliable tool caller: 24 of 25 cases right, with no tool calls on the 5 "no tool" prompts. llama3.1:8b got 22 of 25 and called `web_search` for rephrasing and translation; in this product an unneeded web search means an unneeded permission prompt and outbound query. With the embedder and reranker on the GPU, qwen3:8b generated 12.1 tok/s against llama3.1:8b's 9.9. On the CPU the reranker took about 18 s for 20 pairs against about 0.25 s on the GPU, which rules out CPU reranking.
- **Consequences:** Peak VRAM is about 5.9 of 6 GB and Ollama keeps about a third of the layers on the CPU even with the LLM alone, so nothing else may use the GPU (ingestion runs one job at a time). The tool results come from one run of 25 cases, so they are re-checked on the agent's real prompts in Phase 6.

## ADR-021: Chroma as a server; the ingestion worker embeds on the CPU
- **Status:** Accepted (2026-11-23)
- **Decision:** Chroma 1.5.9 runs as a Docker service (loopback port 8001, telemetry off) instead of the embedded `PersistentClient`. The ARQ worker is the only writer of Chroma and of the per-KB bm25s files (written to a new folder, then swapped in by rename). The worker embeds with BGE-M3 on the CPU (`INGEST_DEVICE=cpu`); the API keeps the GPU copy for queries.
- **Why:** The API (reads) and the worker (writes) are separate processes, and Chroma's embedded mode is not safe across processes. A second fp16 BGE-M3 on the GPU would not fit next to the LLM (ADR-020: ~5.9 of 6 GB already used). CPU ingestion of the 35-document sample corpus (623 chunks) took about 8 minutes, which is acceptable for background work.
- **Consequences:** One more container. Uploads are slower to become `ready` than with GPU embedding; `scripts/ingest_sample.py --device cuda` exists for bulk loads with the API stopped.

## ADR-022: Only qwen3:8b is kept in Ollama
- **Status:** Accepted (2026-11-23). Amends ADR-020, which kept llama3.1:8b as a fallback.
- **Decision:** `llama3.1:8b` and `mistral:7b-instruct` were removed from Ollama at Ganesh's request; `qwen3:8b` is the only local model.
- **Why:** Disk space (about 9 GB) and no planned use: the benchmark already chose qwen3:8b, and the provider switch (ADR-003) covers comparisons.
- **Consequences:** Re-running the Phase 0 comparison needs `ollama pull llama3.1:8b` first. `eval/bench_models.py` now defaults to qwen3:8b only.

## ADR-023: Retrieval pipeline: hybrid RRF, rerank the top 20, parent expansion
- **Status:** Accepted (2026-11-23)
- **Decision:** Per question, dense (BGE-M3) and BM25 search over the global KB and the caller's own private KB, 20 candidates per list; RRF (k = 60); keep the fused top 20; rerank with bge-reranker-v2-m3; keep the best chunk per section and attach the full section text; return the top 5. Chunks whose document is deleted or not ready are dropped by a Postgres check before reranking.
- **Why (EVALUATION.md, Retrieval ablation):** Recall@5 0.883, MRR@10 0.915 and NDCG@10 0.887 against the v1-like baseline's 0.792 / 0.782 / 0.738, at 279 ms p50. Dense-only with the same reranker got MRR 0.898; reranking the top 40 gained one item of recall but lost ranking quality and cost 45% more time. bge-reranker-base was not compared (download skipped); revisit only if latency becomes a problem.
- **Consequences:** BM25 must never be used without the reranker (it lowered recall on its own). The reranker is required on the GPU (ADR-020).

## ADR-024: Phase 5 answering: logistic-regression gate at 0.5, condense only when needed, per-user answer cache
- **Status:** Accepted (2026-11-23)
- **Decision:**
  - Gate: logistic regression on four reranker features (top1, gap, mean3, agree), cut-off 0.5, fitted by `eval/run_gate.py` and stored as plain coefficients in `app/retrieval/gate.json` (no pickle).
  - Condense: the follow-up rewrite runs only when the thread has history *and* the message refers back (it, that, they, "and ...", "what about ...") or has under 4 words.
  - Routing to "summarise" checks the user's own words as well as the rewrite.
  - Answer cache key: user id + normalised standalone question + KB versions of every readable scope + model + prompt version; only grounded KB answers are cached (7 days).
  - The chat graph runs in LangGraph with the Postgres checkpointer; on Windows the API runs on the selector event loop (`--loop asyncio:SelectorEventLoop`) because psycopg cannot use the Proactor loop.
- **Why:**
  - The gate's false-answer rate is 0.05 at 0.5 against 0.40 at 0.3 (EVALUATION.md); a refusal becomes a web-search offer in Phase 6, while a false answer is a guess (PRD F7).
  - Rewriting standalone questions cost about 4 s per turn in the live smoke run and changed their wording, which defeated the cache.
  - Keying the cache per user means an answer quoting one user's private document can never be served to another; KB versions make every upload or delete invalidate old answers without scanning Redis.
- **Consequences:** About 1 in 5 answerable questions is refused at this cut-off, mostly paraphrases; Phase 7 revisits this with condensed follow-ups and more labelled data. Two users asking the same global question do not share a cache entry.

## ADR-025: Projects (chats + own files) and an effort setting
- **Status:** Accepted (2026-11-23), Ganesh's choice; implemented with Phase 8.
- **Decision:**
  - A **Project** belongs to one faculty member and groups conversations and its own uploaded files (Gemini's "notebook", Claude's "project"). A chat inside a project searches the global KB, the user's private KB and the project's files. Project files live in their own scope (`kb_project_<id>` Chroma collection and BM25 index), owned by the user and isolated exactly like private KBs (ADR-004); deleting a project removes its chats, files and index entries.
  - **Effort** per message, chosen with a slider in the input bar's "+" drawer:
    - Low: rerank the fused top 20, use 3 sources, short answer (fastest).
    - Medium (default): the ADR-023 pipeline, 5 sources.
    - High: rerank the fused top 40, use 8 sources, detailed answer.
- **Why:** Faculty work in separate contexts (a course, NAAC criterion work, a research proposal); a project keeps those files and chats together and puts its files in front of the retriever. Effort exposes a measured trade-off: reranking the top 40 cost 45% more retrieval time for about one extra item of Recall@5 (EVALUATION.md), and answer length drives generation time on a 12 tok/s model.
- **Consequences:** New `projects` table, `threads.project_id` and `documents.project_id`; the retriever gains a project scope; the answer cache key includes the project's KB version and the effort level; isolation tests cover projects. Effort levels are measured with `eval/run_retrieval.py` before the UI ships them.

## ADR-026: Phase 6 agent and web search: details of ADR-007 and ADR-008
- **Status:** Accepted (2026-11-23)
- **Decision:**
  - **Router:** BGE-M3 similarity to labelled examples, margin 0.05 over "question", plus explicit commands ("summarise ...", "remember that ..."). A summary route chosen by similarity falls back to the question path when no document name matches.
  - **Agent step** runs only when the gate or the LLM finds no answer in the KBs. qwen3 picks one tool by function calling: `web_search`, `list_my_documents`, `summarize_document` (or none). It sees only the standalone question, never retrieved text, so instructions planted in documents cannot steer it.
  - **Web search:**
    - The proposed query is PII-scrubbed (emails, phones, extensions, Aadhaar, PAN, roll numbers, long digit runs, titled names, the user's name, and names from the user's private documents) before the user sees it.
    - The admin switch, then the user's mode, decides: off → refuse; "always" → search; "ask" → `interrupt()`, and the SSE stream ends with `permission_request`. `POST /threads/{id}/permission` resumes with always / once / deny, and "always" sets the user's mode (revocable in settings).
    - A new message while a request is pending counts as deny.
    - Every outcome is a `web_search_audit` row; `query_sent` is set only when the query actually left the machine.
  - **Web results:** SearXNG snippets only (no page fetches, so one outbound request per approval), reranked locally; web answers are never cached.
  - **Preferences:** saved only on explicit "remember ..." commands, in the LangGraph Postgres Store, at most 10 per user, listed and deleted at `/api/me/preferences`, included in answer prompts and in the cache key.
  - **Answer guards:** a refusal from the answering LLM is held back (not streamed) and handed to the agent. A question naming a year that no retrieved passage mentions is treated as unanswerable. `PROMPT_VERSION` is bumped whenever prompts or answering logic change, so stale cached answers expire.
- **Why:** Keeps the fixed-graph design (ADR-002) while letting the model choose among a few safe actions; the only outbound data stays a short, scrubbed query the user has seen.
- **Consequences / known limits:** The 8B model can still answer a question from a related but wrong passage (live example: "latest UGC regulations in 2026" answered with the 2009 anti-ragging regulation cited in a 2026 policy); the year guard catches only years absent from the passages. Phase 7 measures faithfulness with RAGAS. Snippet-only web answers can be thin.

## ADR-027: Docker packaging: one backend image, app services behind a compose profile
- **Status:** Accepted (2026-12-22)
- **Decision:**
  - `backend/Dockerfile` builds one image (multi-stage, `python:3.12-slim`, `uv sync --locked --no-dev`, Tesseract, non-root) used by three services: `api` (uvicorn), `worker` (arq) and `migrate` (`alembic upgrade head`, a one-shot run by hand, never on API start).
  - CPU PyTorch by default, as the lock file resolves it on Linux. `TORCH_VARIANT=cu130` swaps in the CUDA wheel of the same version; `docker-compose.gpu.yml` uses it and reserves a GPU for the api only.
  - `migrate`, `api`, `worker` and `web` sit under the compose profile `app`, so `docker compose up -d` still starts only the infra used in daily development. Ollama stays native and is reached at `host.docker.internal:11434`.
  - `web` is the built frontend behind nginx, which proxies `/api` to the api with buffering off for SSE.
  - Uploads and BM25 indexes live on a shared `app_data` volume; model weights on a `hf_cache` volume.
- **Why:** The laptop workflow (native API on the GPU, ADR-020/021) must not change, while a reviewer or a Linux GPU host can start the whole stack with one command. Running migrations explicitly keeps schema changes deliberate and avoids several replicas racing on start.
- **Consequences:** On CPU, reranking 20 passages takes about 18 s, so the CPU image is for demos; real use needs the GPU override. The CUDA image is about 5 GB larger and is not built in CI.

## ADR-028: Phase 8 implementation details of ADR-025 (projects, effort, admin)
- **Status:** Accepted (2026-12-22)
- **Decision:**
  - **Scopes as one type:** `KbScope(kind, id)` in `app/retrieval/scope.py` names a knowledge base: `global`, `private` (owner id) or `project` (project id). It gives the Chroma collection and BM25 index name (`kb_global`, `kb_user_<hex>`, `kb_project_<hex>`) and the KB version key (`global`, `user:<id>`, `project:<id>`). `services/kb.readable_scopes` and `readable_documents` are the single rule for what a request may read; the retriever, the summarise and list-documents tools all use it.
  - **Project documents** are `documents` rows with `scope = 'project'`, the owner's `owner_id` and a `project_id`; a CHECK constraint ties scope to the two columns. Duplicate detection is per KB: unique `(owner_id, project_id, sha256)` with NULLs not distinct. Files go to `uploads/projects/<project id>/`.
  - **The project comes from the thread row**, which the API loads with the caller's id, and is passed in the graph config; the request body never names the project of a message. The retriever's SQL check also requires `owner_id = caller`, so even a forged project id returns nothing.
  - **Deleting a project** deletes its threads (and their LangGraph checkpoints), document rows and upload folder in the request, then a `purge_project` worker job drops the whole Chroma collection and BM25 index.
  - **Effort** is validated by pydantic and stored in the graph state (so a turn resumed after a web-permission pause keeps it). Passages share a 16,000-character context budget (at most 3,000 each), so 8 passages at high effort still fit the 8k context.
  - **Admin users:** "disabled" is the existing `users.is_active` column. New accounts and password resets get a random `token_urlsafe(12)` password, returned once and stored as an Argon2id hash. Stats come from `documents` and `query_log` counts only (last 7 days for queries).
- **Why:** One scope type keeps the isolation rule in one place instead of `owner_id is None` checks spread over the code, which is how a third scope could leak.
- **Consequences:** `PROMPT_VERSION` is `p5`. The effort levels' latency and recall still have to be measured with `eval/run_retrieval.py` before the numbers are quoted.

## ADR-029: Phase 7 tuning: summary word for the router, query embedder on the CPU, chunk size and k kept
- **Status:** Accepted (2026-12-22)
- **Decision:**
  - **Router:** the embedding router may pick `summarise` only when the message contains a summary word (summary, sum up, overview, tl;dr, gist, key points, recap ...); otherwise it is a `question`. Golden item g-005 (a question about reporting an internship PPO to the T&P Cell) was routed to a full-document summary that took about 69 s.
  - **GPU memory:** the API embeds queries on the CPU by default (`EMBED_DEVICE=cpu`); the reranker stays on the GPU (`ML_DEVICE`), the ingestion worker already embeds on the CPU (ADR-021). `LLM_NUM_GPU` (Ollama `num_gpu`, layers on the GPU) is available but unset, so Ollama still chooses the split. `LLM_NUM_CTX` stays 8192.
  - **Chunk size** stays 300 tokens with 50 overlap; **k** (passages to the LLM) stays effort-dependent, 5 at medium (ADR-028).
- **Why:**
  - On Windows, when the 6 GB card runs out, the driver pages GPU memory to system RAM instead of failing. With BGE-M3 and the reranker loaded first, qwen3:8b had 2.9 GB of its GPU allocation in shared memory and prompt evaluation took 6.5 s (p50). Moving only the query embedder to the CPU cut shared memory to 2.0 GB and first-token p50 from 7.5 s to 1.7 s, for about 0.1 s more retrieval (EVALUATION.md, Latency).
  - A 4096 context was slightly faster still, but high effort sends up to 16,000 characters of passages, which does not fit with the prompt and history.
  - 300 and 500-token chunks rank the same on the sample corpus (most sections are shorter than 300 tokens); 150 loses recall. Higher k trades precision for recall (EVALUATION.md, Effort levels), which is what the effort setting exposes.
- **Consequences:** Ollama still keeps about a third of qwen3:8b on the CPU on this card, so answers are not as fast as on an 8 GB GPU. A machine with more VRAM can set `EMBED_DEVICE=cuda`. Router recall for real summary requests depends on the word list.

## ADR-030: RAGAS judge is the local qwen3:8b; Gemini stays supported
- **Status:** Accepted (2026-12-22), Ganesh's choice
- **Decision:**
  - `eval/run_ragas.py judge --judge ollama` grades answers with the same local qwen3:8b through Ollama's OpenAI-compatible endpoint, with thinking off (`reasoning_effort="none"`), temperature 0 and `max_tokens` 8192. Embeddings for answer relevancy use the app's BGE-M3.
  - `--judge gemini` still works (key from the environment, rate-limited by `--rpm`), as ADR-003 allows for the synthetic corpus.
  - Generation and judging are separate steps: `generate` saves answers and contexts to a report, `judge` scores that report with per-item saves, so a run can resume and the same answers can be judged by another model later.
- **Why:** No API key or quota is needed, and nothing leaves the machine, not even sample data. It is fully reproducible on the laptop.
- **Consequences:** A model grading its own answers is biased in its favour (self-preference), and an 8B judge is less reliable than a large one. The scores are reported as "judged by qwen3:8b" and are best used to compare configurations, not as absolute quality. One item needs about 11 judge calls (about 2.5 min on the 6 GB GPU).
