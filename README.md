# College RAG Assistant

A private AI assistant for college faculty that runs entirely on the college's own machine.

Faculty hesitate to paste confidential material (marks, committee minutes, research drafts) into public AI tools. This assistant uses a **local LLM**, answers from a **global college knowledge base** and each faculty member's **private knowledge base**, cites the exact document and page, and searches the web only after asking permission.

> **Status:** in development. See [docs/ROADMAP.md](docs/ROADMAP.md) and [docs/PROGRESS.md](docs/PROGRESS.md).

## Highlights (planned)

- **Corrective + agentic RAG** on a hybrid retrieval core: BM25 + BGE-M3 dense search, Reciprocal Rank Fusion, cross-encoder reranking, parent-section expansion.
- **Strict per-user isolation:** separate vector collection, keyword index, cache and memory per user, verified by an automated test.
- **Permissioned web search:** the agent proposes a scrubbed query; the user chooses *Always allow*, *Allow once* or *Deny*.
- **LangGraph agent** with function calling and persistent memory, running on local models through Ollama.
- **Measured, not claimed:** retrieval (Recall@k, Precision@k, NDCG, MRR) and generation (RAGAS) evaluation with ablations.

## Stack

Python, FastAPI, LangChain, LangGraph, Ollama, ChromaDB, bm25s, sentence-transformers (BGE-M3, BGE reranker), scikit-learn, PostgreSQL, Redis, SearXNG, React + Vite + TypeScript, Docker Compose, GitHub Actions, RAGAS.

## Documentation

| Doc | What's in it |
|---|---|
| [PRD](docs/PRD.md) | Problem, users, features, examples |
| [Architecture](docs/ARCHITECTURE.md) | Flows, components, data model |
| [Decisions](docs/DECISIONS.md) | Architecture decision records |
| [API](docs/API.md) | Endpoints and streaming events |
| [Security](docs/SECURITY.md) | Privacy and isolation guarantees |
| [Evaluation](docs/EVALUATION.md) | Method and results |
| [Test data](docs/TEST_DATA.md) | Synthetic corpus and golden questions |

## Quick start

Added once Phase 0 is complete.

---

All bundled documents are synthetic samples and are **not official TCET documents**.
