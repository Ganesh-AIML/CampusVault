# API Contract

Base path: `/api`. JSON unless stated. Auth: JWT in an httpOnly, `SameSite=Strict` cookie set by `/auth/login`. The server derives the user from the cookie only.

Status: auth, documents, chat (with web permission), settings and health are **implemented**; projects and admin users/stats are planned. Update this file whenever an endpoint changes.

## Auth
| Method | Path | Role | Notes |
|---|---|---|---|
| POST | `/auth/login` | public | `{email, password}` → sets cookie, returns `{id, name, role}` |
| POST | `/auth/logout` | any | clears cookie |
| GET | `/auth/me` | any | current user |

## Chat
| Method | Path | Role | Notes |
|---|---|---|---|
| GET | `/threads` | faculty | caller's threads only |
| POST | `/threads` | faculty | `{title?}` → `{id}` |
| GET | `/threads/{id}/messages` | faculty | 404 if thread not owned by caller |
| DELETE | `/threads/{id}` | faculty | deletes messages and checkpoints |
| POST | `/threads/{id}/messages` | faculty | `{content}` → **SSE stream** (below) |
| POST | `/threads/{id}/permission` | faculty | `{request_id, decision: "always"\|"once"\|"deny"}` → resumes the paused run as an SSE stream |

### SSE events (`text/event-stream`)
| Event | Data |
|---|---|
| `route` | `{route: "cache"\|"question"\|"summarise"\|"small_talk"\|"remember"\|"web"}` |
| `token` | `{text}` |
| `sources` | `[{kb: "global"\|"private"\|"web", document_id?, title, page?, url?}]` |
| `permission_request` | `{request_id, query}` (stream then ends; client calls `/permission`) |
| `done` | `{message_id, latency_ms, cache_hit}` |
| `error` | `{code, message}` |

## Projects (planned, Phase 8, ADR-025)
| Method | Path | Role | Notes |
|---|---|---|---|
| GET / POST | `/projects` | faculty | caller's projects / `{name}` → `{id}` |
| PATCH / DELETE | `/projects/{id}` | faculty | rename / delete with its chats, files and index entries; 404 if not owned |
| GET / POST | `/projects/{id}/documents` | faculty | list / upload project files (multipart, → 202) |
| POST | `/threads` | faculty | gains optional `{project_id}` |
| POST | `/threads/{id}/messages` | faculty | gains optional `{effort: "low"\|"medium"\|"high"}` (default medium) |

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
| Method | Path | Notes |
|---|---|---|
| GET / POST | `/admin/documents` | global documents (list / upload → 202) |
| DELETE | `/admin/documents/{id}` | global only; cannot touch private docs |
| GET / POST | `/admin/users` | list / create faculty |
| PATCH | `/admin/users/{id}` | disable, reset password |
| GET | `/admin/stats` | aggregates only (no text) |
| PATCH | `/admin/settings` | `{web_search_enabled: bool}` |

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
