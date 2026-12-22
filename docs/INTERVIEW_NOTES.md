# Interview Notes

Plain-language answers Ganesh should be able to give. Design answers can be written now; anything with a number must reference EVALUATION.md and is filled only after measurement.

## The pitch (30 seconds)
Faculty don't trust public AI tools with confidential files. I built a private assistant that runs a local LLM on the college machine. It answers from a college-wide knowledge base and each teacher's private documents, cites the page, keeps users strictly isolated, and only searches the web after the user approves the exact query.

## Design questions

**Why RAG and not fine-tuning?**
Documents change every semester and each user has different private files. RAG updates instantly by re-indexing, gives citations, and keeps private data out of model weights.

**Why hybrid search?**
Dense embeddings catch meaning ("leave rules for sickness" → medical leave). BM25 catches exact terms that embeddings blur: codes like "ATKT", form numbers, names. Together they miss less.

**Why Reciprocal Rank Fusion?**
BM25 scores and cosine similarities are on different scales, so adding them is meaningless without tuning. RRF only uses each document's rank in each list: score = Σ 1/(60 + rank). Simple and robust.

**Why a cross-encoder reranker?**
The embedding model encodes question and chunk separately (fast, approximate). A cross-encoder reads them together and scores relevance much more accurately, but it is slow, so it only reranks the top ~20 candidates.

**What is parent expansion?**
Small chunks are best for matching; large sections are best for answering. We search small chunks, then give the LLM the whole section they came from.

**Why a fixed LangGraph workflow instead of a ReAct agent?**
Small local models get lost in open-ended tool loops. A fixed graph puts the LLM in charge only where judgement is needed (which tool, what query), so behaviour is predictable, fast and testable.

**How does "answerable or not" work without asking the LLM?**
Features from the reranker scores (best score, gap to the second, average of top 3, whether BM25 and dense agree) go into a logistic regression trained on labelled questions. It runs in milliseconds.

**How do you guarantee isolation?**
Identity comes only from the login token. Each user has a separate vector collection and keyword index, and the retriever can only open the global store plus the caller's own. Cache keys include the user id. An automated test plants a secret in one user's document and checks another user can never retrieve it.

**How does the web permission prompt work?**
The agent proposes a search query through function calling. We scrub personal data, then LangGraph's `interrupt()` pauses the run and the UI shows the exact query with Always allow / Allow once / Deny. The answer resumes from the saved checkpoint. Every sent query is logged.

**Why not Pinecone?**
It's a cloud service. The whole point is that confidential data stays on-premise, so we use ChromaDB locally and benchmarked FAISS.

**How do you handle a "large context window" on a 6 GB GPU?**
We don't rely on a huge window. Retrieval brings the right sections, history is summarised, and whole-document summaries use map-reduce.

**How do you invalidate the cache when documents change?**
Each knowledge base has a version number that's part of the cache key. Uploading or deleting a document bumps it, so old answers are never reused.

**How did you evaluate it?**
A golden set of ~80 questions with known source sections. Retrieval: Recall@5, Precision@5, MRR, NDCG. Answers: RAGAS faithfulness and relevancy. Plus false-refusal rate and an isolation leak count. Results: see EVALUATION.md (fill after measurement).

## Phase 0: setup and infrastructure

**Why uv instead of pip + requirements.txt?**
uv resolves and installs much faster, and writes a lockfile (`uv.lock`) with exact versions and hashes. CI installs with `uv sync --locked`, so CI and my laptop run the same versions. It also lets me take PyTorch from the CUDA index on Windows and the small CPU build on Linux in one lockfile.

**What runs in Docker and what runs natively, and why?**
Postgres, Redis and SearXNG run in Docker: easy to start, reset and reproduce. Ollama and the API run natively because on Windows the GPU is simplest to use from native processes, and the LLM needs the GPU.

**Why bind container ports to 127.0.0.1?**
By default Docker publishes ports on all network interfaces. On a college network that would expose the database to every machine. Binding to loopback means only processes on this laptop can connect; everything else goes through the authenticated API.

**Why 127.0.0.1 and not localhost?**
On Windows, `localhost` resolves to the IPv6 address first. The containers listen on IPv4 only, so each connection waited about 2 seconds before falling back. I found it because the health check timed out at exactly 2 s; with `127.0.0.1` it took 13 to 75 ms.

**How does config work?**
One `Settings` class (pydantic-settings) reads environment variables and `.env`, validates types, and fails fast at startup if something is wrong (e.g. a weak JWT secret in production). Secrets are `SecretStr`, so printing the settings shows `**********`.

**How do you make sure logs never contain private content?**
An allowlist, not a denylist. Code logs an event name plus fields, and only field names like `user_id`, `latency_ms`, `route` are written; anything else (say `question=`) is dropped and only its name is recorded. `%s` formatting is not applied in app loggers, exception messages are not logged in production, and the HTTP client's URL logging is silenced because SearXNG URLs contain the search query. A test plants a secret phrase and checks it never reaches the log output.

**What does the health endpoint check?**
Database (`SELECT 1`), Redis (`PING`), Ollama (reachable and the configured model is pulled) and SearXNG (`/healthz`, which runs no search). The checks run in parallel with a 2 s timeout each. It returns 503 if anything fails, so a container orchestrator can tell the app is not ready. Errors report only the exception type, because messages can include connection strings with passwords.

**Why does CI skip some tests?**
Tests marked `integration` need Postgres, Redis, Ollama and SearXNG. CI runs lint and all unit tests; integration tests run on my machine where the services exist.

## Phases 5 to 7: router, agent, cache, evaluation

**How does the router decide what kind of message it is, without an LLM?**
It embeds the message with BGE-M3 (already loaded for retrieval) and compares it with a small list of labelled example sentences for "question", "summarise" and "small talk". Another route wins only if it beats "question" by a margin; when unsure it stays a question, because a missed retrieval is the costly mistake. Explicit commands like "summarise ..." or "remember that ..." are matched directly.

**Why the "summary word" rule?**
In a live run, a real question about reporting a PPO to the college shared topic words with a summarise example, so the user got a whole-document summary instead of an answer. Now similarity may pick "summarise" only if the message also contains a plain summary word (summarise, overview, key points, tl;dr, gist, highlights). Topic words alone keep it a question. A test checks that every golden question stays on the question path.

**What does the PII scrubber do?**
Before a web query is shown to the user, it removes personal data with patterns: emails, phone numbers and extensions, Aadhaar and PAN numbers, roll numbers, long digit runs, titled names ("Dr. ...") and the user's own name. It also removes names that appear in the user's private documents, since those are the most likely to leak. The user then sees the cleaned query, so the scrubber is a safety net, not the only check.

**What actually happens when the graph pauses for web permission?**
The web-permission node calls LangGraph's `interrupt()`. LangGraph saves the whole graph state to the Postgres checkpointer and stops; the SSE stream ends with a `permission_request` event. When the user clicks Always / Once / Deny, `POST /threads/{id}/permission` resumes the same thread from that checkpoint, so nothing is recomputed and settings like effort are kept. A new message while a request is pending counts as Deny.

**What is in the answer-cache key, and what is never cached?**
The key is a SHA-256 hash of the user id, the normalised standalone question, the KB version of every scope the user can read (global, private, and the project if any), the model, the prompt version, the effort level and saved preferences. Hashing means questions are not readable from Redis keys. Only grounded answers from the knowledge bases are cached; web answers and refusals are not.

**How does invalidation work without scanning Redis?**
Each knowledge base has a version number in Postgres. Uploading or deleting a document bumps it, so every key built with the old version simply stops matching, and old entries expire on their own after their time limit. Bumping `PROMPT_VERSION` when prompts change does the same for all users.

**Why is a project a separate knowledge base and not a filter on the private one?**
Same reason as private KBs (ADR-004): with one shared collection, a single forgotten filter leaks data. A project gets its own Chroma collection, BM25 index, upload folder and KB version, and only chats inside that project open it. The project id comes from the thread row loaded with the caller's id, never from the request body.

**What do the four RAGAS metrics mean?**
- Faithfulness: the answer is split into claims, and each claim is checked against the passages the LLM read. It measures hallucination.
- Answer relevancy: the judge writes questions that the answer would fit, and we compare them with the real question by embedding similarity. It measures whether the answer is on topic, not whether it is correct.
- Context precision: whether the useful passages are ranked near the top of what was retrieved.
- Context recall: how much of the reference answer can be found in the retrieved passages. It measures whether retrieval brought everything needed.

**Why use an LLM as the judge?**
Answers are free text, so exact-match scoring does not work, and grading dozens of answers by hand for every change is too slow. An LLM judge can check claims against passages at scale and the same way each time. The scores are relative: useful for comparing configs, not as absolute truth.

**Why is the judge the local qwen3:8b, and what is the catch?**
Ganesh chose it: no API key, no quota and nothing leaves the machine, even though the sample corpus would have been allowed on Gemini. The catch is self-preference bias: qwen3 grades answers that qwen3 wrote, and a model tends to agree with its own style and mistakes, so scores may be too generous. An 8B judge is also weaker than a large cloud model. We say this next to the numbers, and the script still supports a Gemini judge for a cross-check.

**FAISS or Chroma?**
FAISS is a library: an index in your own process, very fast, with exact (flat) and approximate (HNSW) search, but persistence, metadata and safe access from several processes are your problem. Chroma is a server with collections, metadata and persistence, so the API can read while the ingestion worker writes. At this corpus size both are fast, so Chroma stays for its features; FAISS is kept behind the same interface as a benchmark (results in EVALUATION.md).

**What was the GPU memory overcommit problem?**
The 6 GB card holds qwen3:8b plus the BGE-M3 embedder and the reranker, which is right at the limit. On Windows the driver does not fail when GPU memory runs out; it quietly pages part of it to system RAM, so the LLM got much slower with no error. I measured three settings with the Windows GPU memory counters. Moving only the query embedder to the CPU (`EMBED_DEVICE=cpu`, now the default) is cheap for one short query (about 0.1 s) and cut the median time to first token from 7.5 s to 1.7 s. The reranker stays on the GPU because on the CPU it is far too slow. `LLM_NUM_GPU` (how many LLM layers Ollama puts on the GPU) exists as a knob but is left unset.

**Why stream with `fetch` over POST instead of `EventSource`?**
The browser's `EventSource` only does GET and cannot send a body, so the question would have to go into the URL, where proxies and logs can record it. We POST the question as JSON and read the response body as a stream with `fetch`, then parse the Server-Sent Events format ourselves (events split by blank lines, chunks that cut an event in half, CRLF). An `AbortController` gives the Stop button, and the httpOnly cookie is sent automatically on the same origin.

## Phase 9: shipping (Docker and CI)

**How is the app packaged?**
One backend image runs three roles: the API (uvicorn), the ingestion worker (arq) and a one-shot `migrate` job (`alembic upgrade head`). It is a multi-stage build: a builder installs exactly the locked dependencies with `uv sync --locked --no-dev`, then only the virtualenv and code are copied into a slim Python image with Tesseract for OCR. It runs as a non-root user. The frontend is built with Node and served by nginx, which also proxies `/api` to the API.

**Why are the app services behind a compose profile?**
`docker compose up -d` must keep starting only Postgres, Redis, SearXNG and Chroma, because on my laptop the API runs natively on the GPU. `--profile app` adds the API, worker and web for a Linux GPU host or a demo. Ollama always stays on the host and containers reach it through `host.docker.internal`.

**Why not run migrations when the API starts?**
Schema changes should be deliberate and visible. With several API replicas, auto-migration on start can race. So `migrate` is a separate command you run once after pulling new code.

**Why does nginx turn off buffering for `/api`?**
Chat answers stream as Server-Sent Events. With buffering on, nginx would collect the tokens and send them in one block at the end, so the user would see nothing until the answer is finished. `proxy_buffering off` and a long read timeout pass tokens through as they arrive.

**Why is the container image CPU-only by default, and what does that cost?**
GitHub Actions and most demo machines have no GPU, and the CPU PyTorch wheel is far smaller. The cost is speed: reranking 20 passages on a CPU takes about 18 s. A build argument swaps in the CUDA wheel, and a GPU override file reserves the GPU for the API on a Linux or WSL2 host.

**What does CI check?**
Lint, the isolation tests as their own named step (they guard the privacy invariants), a retrieval-eval smoke step (metric maths and the golden set validated against the corpus, with no model download), the full non-integration test suite, the frontend lint/test/build, and a Docker build of both images when their files change.

## Phase 8: projects, effort and admin

**What is a project and how is it isolated?**
A faculty member's workspace with its own chats and files. Its files are a third kind of knowledge base with their own Chroma collection and BM25 index (`kb_project_<id>`), upload folder and KB version. A chat inside the project searches global + private + that project; any other chat never opens the project's index. Another user gets 404 for every project route.

**Where does the project of a chat message come from?**
From the thread row, loaded with the caller's id from the JWT. The message body cannot name a project. The retriever's SQL check also requires the document owner to be the caller, so a forged project id would return nothing.

**What does the effort setting change?**
Low: the reranker sees the fused top 20 and the LLM gets 3 passages and is asked for a short answer. Medium: the default 20 and 5. High: 40 and 8, with a detailed answer. Effort is part of the answer-cache key, so a short cached answer is never served for a "high" request.

**How does disabling a user work if JWTs are stateless?**
Every request loads the user row again, so `is_active = false` takes effect on the next request, not when the token expires. Login for a disabled account gives the same error as a wrong password, so it does not reveal the account state.

**What can the admin see in stats?**
Counts only: users, documents per scope and status, queries per route, cache hit rate and median latency. No text, no file names, nothing per faculty member.

## Numbers to quote (only after they exist in EVALUATION.md)
| Claim | Value | EVALUATION.md row |
|---|---|---|
