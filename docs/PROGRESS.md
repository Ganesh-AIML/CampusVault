# Progress Log

Newest entry first. Each entry: date, done, next, blockers / open questions.

---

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
