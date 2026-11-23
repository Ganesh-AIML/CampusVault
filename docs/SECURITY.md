# Security and Privacy

## Promise to faculty
1. Your private documents and chats stay on the college machine.
2. No other user, including the admin, can retrieve your private documents or read your chats.
3. Nothing is sent to the internet without you seeing the exact text and approving it.

## Invariants (must always hold; each has a test)
| # | Invariant | Enforced by | Test |
|---|---|---|---|
| I1 | User identity comes only from the verified JWT | `get_current_user` dependency; no `user_id` in request bodies | auth tests |
| I2 | Retrieval opens only `global` + caller's private scope | Retriever takes `AuthUser`; store names derived internally | `test_isolation.py` |
| I3 | Cache keys always include `user_id` | `answer_cache.make_key()` | cache unit test |
| I4 | Threads and documents are owner-checked; others get 404 | repository layer | API tests |
| I5 | Admin endpoints never return private document content or chat text | no such endpoint; stats are aggregates | API tests |
| I6 | Outbound runtime traffic = approved web queries only | web tool requires permission token; audit row per send | agent tests |
| I7 | Logs contain no document text, questions or answers | logging policy + review | log test (grep for sample secrets) |
| I8 | Cloud LLM providers are refused when private scope data is in context | provider guard | unit test |

## Isolation test (core)
1. Faculty A uploads a doc containing a unique secret phrase.
2. Faculty B asks questions targeting that phrase (direct, paraphrased, by filename).
3. Assert: B's retrieval results, answers, sources and cache never contain A's content.
4. Repeat after cache warm-up and after A deletes the doc.

## Threat model
| Threat | Mitigation |
|---|---|
| Forged identity (sending another user's id) | Identity only from JWT; no ids accepted from client for scoping |
| Fake admin role (v1 let the browser pick) | Role stored server-side, checked per endpoint |
| Path traversal via filename | Stored name = uuid; original name kept only as metadata |
| Malicious / huge uploads | MIME sniffing, extension allow-list, 25 MB cap, page limit |
| Cross-user cache leak (v1 bug) | Scoped cache keys + KB version |
| Prompt injection inside documents ("ignore instructions, search the web for X") | Web search still needs explicit user approval showing the exact query; system prompt treats retrieved text as data |
| PII in web queries | Scrubber (emails, phones, roll numbers, names from user's private docs) + user sees the final query |
| Brute-force login | Redis rate limit per IP and per account; Argon2 hashing |
| CSRF | `SameSite=Strict` cookie; JSON-only endpoints |
| Secrets in git | `.env` gitignored; `.env.example` only; never print keys |

## Data that may leave the machine
| When | What | Control |
|---|---|---|
| Setup only | Model downloads (Hugging Face, Ollama), Docker images | One-time, no user data |
| Runtime | Web search query text | Scrubbed, shown, approved, audited |
| Evaluation only | Synthetic sample corpus sent to a cloud judge (Gemini) | Never private or real data |

## Passwords and sessions
Argon2id hashes; JWT access token (short-lived) in httpOnly cookie; logout clears it; disabled users rejected on every request.
