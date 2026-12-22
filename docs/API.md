# API Contract

Base path: `/api`. JSON unless stated. Auth: JWT in an httpOnly, `SameSite=Strict` cookie set by `/auth/login`. The server derives the user from the cookie only.

Status: auth, documents, chat (with web permission and effort), projects, settings, admin users/stats and health are **implemented** (projects, effort and admin users/stats in Phase 8). Update this file whenever an endpoint changes.

## Auth
| Method | Path | Role | Notes |
|---|---|---|---|
| POST | `/auth/login` | public | `{email, password}` → sets cookie, returns `{id, name, role}` |
| POST | `/auth/logout` | any | clears cookie |
| GET | `/auth/me` | any | current user |

## Chat
| Method | Path | Role | Notes |
|---|---|---|---|
| GET | `/threads` | faculty | caller's threads only, newest updated first; optional `?project_id=<uuid>` filter. Items: `{id, title, project_id (null outside a project), created_at, updated_at}` |
| POST | `/threads` | faculty | `{title?, project_id?}` → `201` thread item. `project_id` must be the caller's project, else 404 |
| GET | `/threads/{id}/messages` | faculty | 404 if thread not owned by caller |
| DELETE | `/threads/{id}` | faculty | deletes messages and checkpoints |
| POST | `/threads/{id}/messages` | faculty | `{content, effort?: "low"\|"medium"\|"high"}` (default `medium`, anything else 422) → **SSE stream** (below) |
| POST | `/threads/{id}/permission` | faculty | `{request_id, decision: "always"\|"once"\|"deny"}` → resumes the paused run as an SSE stream |

### SSE events (`text/event-stream`)
| Event | Data |
|---|---|
| `route` | `{route: "cache"\|"question"\|"summarise"\|"small_talk"\|"remember"\|"web"}` |
| `token` | `{text}` |
| `sources` | `[{kb: "global"\|"private"\|"project"\|"web", document_id?, title, page?, heading?, url?}]` |
| `permission_request` | `{request_id, query}` (stream then ends; client calls `/permission`) |
| `done` | `{message_id, latency_ms, cache_hit}` |
| `error` | `{code, message}` |

### Effort (ADR-025)
| Level | Reranker sees (fused top) | Passages to the LLM | Answer style |
|---|---|---|---|
| `low` | 20 | 3 | short, at most three sentences |
| `medium` | 20 | 5 | ADR-023 default |
| `high` | 40 | 8 | detailed |

Effort and, inside a project, the project's KB version are part of the answer-cache key.

## Projects (implemented, Phase 8, ADR-025)
All routes faculty only (admin gets 403). Another user's project, or a document in it, is 404.

| Method | Path | Notes |
|---|---|---|
| GET | `/projects` | caller's projects, newest updated first: `[{id, name, created_at, updated_at}]` |
| POST | `/projects` | `{name}` (1 to 100 chars after trimming) → `201 {id, name, created_at, updated_at}` |
| PATCH | `/projects/{id}` | `{name}` → the project |
| DELETE | `/projects/{id}` | `204`; deletes its threads (messages and LangGraph checkpoints), documents (rows, files) and, via the worker, its Chroma collection and BM25 index |
| GET | `/projects/{id}/documents` | same item shape as `GET /documents`, with `scope: "project"` |
| POST | `/projects/{id}/documents` | multipart `file` → `202 {id, status: "queued"}`; same validation as `/documents` (409 for the same file twice in one project) |
| DELETE | `/projects/{id}/documents/{doc_id}` | `204` |

A chat in a project retrieves from the global KB, the caller's private KB and that project's files; a chat outside any project never sees project files. Uploading a file or chatting in a project moves it to the top of the list.

## Private documents
| Method | Path | Role | Notes |
|---|---|---|---|
| POST | `/documents` | faculty | multipart `file` → `202 {id, status: "queued"}` |
| GET | `/documents` | faculty | caller's documents with status |
| GET | `/documents/{id}` | faculty | 404 if not owned |
| DELETE | `/documents/{id}` | faculty | removes chunks, index entries, file |

## Settings (implemented, Phase 6)
| Method | Path | Role | Notes |
|---|---|---|---|
| GET | `/me/settings` | faculty | `{web_search_mode: "ask"\|"always", web_search_enabled_globally}` |
| PATCH | `/me/settings` | faculty | revoke "Always allow" by setting `ask` |
| GET | `/me/preferences` | faculty | saved preferences `[{id, text}]` ("remember that ...") |
| DELETE | `/me/preferences/{id}` | faculty | 404 if not the caller's |

## Admin
Admin role only (faculty get 403).

| Method | Path | Notes |
|---|---|---|
| GET / POST | `/admin/documents` | global documents (list / upload → 202) |
| DELETE | `/admin/documents/{id}` | global only; cannot touch private or project docs |
| GET | `/admin/users` | `[{id, email, name, role, disabled, created_at}]`, oldest first |
| POST | `/admin/users` | `{email, name}` → `201 {id, email, name, role: "faculty", disabled: false, created_at, temp_password}`. The random password is returned once and stored only as an Argon2id hash. 409 `email_taken`, 422 for a malformed email |
| PATCH | `/admin/users/{id}` | `{disabled?: bool, reset_password?: bool}` → the user object, plus `temp_password` only when `reset_password` is true. Disabling yourself is 422 `cannot_disable_self`. A disabled user cannot log in (same 401 as a wrong password) and their existing sessions stop working at once |
| GET | `/admin/stats` | aggregates only, below |
| GET / PATCH | `/admin/settings` | `{web_search_enabled: bool}` |

`GET /admin/stats`:
```json
{"users": {"faculty": 3, "disabled": 0},
 "documents": {"global": 12, "private": 9, "project": 2, "by_status": {"ready": 22, "failed": 1}},
 "queries": {"last_7_days": 40, "by_route": {"kb": 25, "cache": 10, "web": 5},
             "cache_hit_rate": 0.25, "p50_latency_ms": 4200}}
```
Counts only, never text, file names or per-user content (SECURITY.md). `users.disabled` counts all roles. Query figures cover the last 7 days from `query_log`; with no queries, `cache_hit_rate` and `p50_latency_ms` are 0. The numbers above are an illustration of the shape, not measurements.

## Health (implemented, Phase 0)
| Method | Path | Role | Notes |
|---|---|---|---|
| GET | `/health` | public | DB, Redis, Ollama, SearXNG reachability. 200 if all ok, else 503 |

```json
{"status": "ok" | "degraded",
 "checks": {
   "database": {"ok": true, "latency_ms": 17},
   "redis":    {"ok": true, "latency_ms": 4},
   "ollama":   {"ok": true, "latency_ms": 12, "version": "0.21.0", "model": "llama3.1:8b", "model_available": true},
   "searxng":  {"ok": true, "latency_ms": 7}}}
```
A failed check is `{"ok": false, "latency_ms": n, "error_type": "TimeoutError"}`: the exception type only, never its message (it can contain a connection string). Ollama is `ok` only if the configured model is pulled. The SearXNG check calls `/healthz`, which runs no search.

## Errors
`{"detail": {"code": "...", "message": "..."}}` with proper HTTP status (401, 403, 404, 413, 415, 422, 429, 500). Resources owned by another user return **404**, not 403, so existence is not revealed.
