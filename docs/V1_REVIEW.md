# v1 Review (2026-11-21)

v1 path (reference only, do not modify): `C:\Users\ganesh\OneDrive\Pictures\Desktop\My GITHUB\college-ai-assistant`. One commit (March 2026), about 600 lines of Python plus a vanilla HTML/JS frontend. Git remote: `Ganesh-AIML/Indegineous_LLM`.

## What actually ran
`question → Chroma vector search (top 5 shared + top 3 personal) → Mistral 7B via Ollama → answer`

## Claimed vs real
| Claimed | Reality in v1 |
|---|---|
| Hybrid BM25 + vector | `bm25_search.py`, `merge_results.py` never called; `vector_search.py` missing imports |
| Cross-encoder reranking | `reranker.py` never called |
| Confidence threshold | `CONFIDENCE_THRESHOLD` defined, unused |
| Llama 3.1 8B + Mistral 7B | Only Mistral used (hard-coded); Llama not pulled |
| LangChain, LlamaIndex | Installed, never imported |
| Session memory | Broken: stored `question/answer`, prompt read `role/content` |
| Pinecone, tool calling | Not present |

## Defects to avoid in v2
- **Auth:** browser-only; any password works; user picks "admin". Backend had no auth.
- **Isolation:** personal collection chosen by client-supplied `session_id`.
- **Cache leak:** cache keyed by question text only, shared across users.
- **Path traversal:** upload filename used directly in the file path.
- **Chunking:** fixed 500 characters, per page, cuts words; duplicate ids on re-upload; no dedupe/delete.
- **Efficiency:** BGE-M3 loaded twice; BM25 rebuilt per query; no LLM timeout; blocking endpoints.
- **Errors:** `return {...}, 400` returns HTTP 200 in FastAPI.
- **Tests:** print scripts, not pytest; `test_retrieval.py` would fail.
- **Data:** no college documents; contained another person's résumé.
- **Repo hygiene:** a 3.3 MB `structure.txt` committed; unpinned requirements; debug prints.

## Worth carrying over
- The idea and UI flow (login → chat → uploads, admin page), restyled in React.
- Model choices as starting candidates: BGE-M3 embeddings, BGE reranker, Ollama.
- The grounded prompt idea ("answer only from documents, otherwise say so"), strengthened with citations.
