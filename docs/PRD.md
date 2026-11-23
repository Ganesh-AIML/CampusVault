# Product Requirements

## Problem

College faculty work with confidential material: internal marks, committee minutes, research drafts, student records. They avoid public AI tools because uploads leave the college. They still need an assistant that can answer from college rules and from their own files, quickly and with sources.

## Goal

A local-first assistant that:
1. runs the LLM on the college's own hardware;
2. answers from a **global knowledge base** (college-wide documents uploaded by the admin) and a **private knowledge base** (each faculty member's own uploads);
3. guarantees one user's private data never reaches another user;
4. falls back to web search only with the user's permission.

## Non-goals

- Fine-tuning models.
- Multi-college tenancy.
- Mobile apps.
- Job matching or recommendation of jobs.
- Admin access to faculty private content (deliberately impossible).

## Users

| Role | Can do |
|---|---|
| **Admin** | Manage the global knowledge base and faculty accounts; see aggregate usage stats; turn web search off college-wide |
| **Faculty** | Chat; manage private documents; summarise documents; manage web-search permission |

## Features

### Admin
| ID | Feature | Acceptance criteria |
|---|---|---|
| A1 | Upload global documents (PDF, DOCX, scanned PDF) | File is queued, indexed in the background, status shows `ready` or `failed` with a reason |
| A2 | Replace / delete global documents | Old chunks are removed from vector and keyword indexes; cached answers are invalidated |
| A3 | Manage faculty accounts | Create, disable, reset password |
| A4 | Usage stats | Counts and latencies only: questions per day, cache hit rate, documents, failures. No question or answer text |
| A5 | Global web-search switch | When off, no user can trigger a web search |

### Faculty
| ID | Feature | Acceptance criteria |
|---|---|---|
| F1 | Login | Server-verified JWT; wrong password rejected; disabled users rejected |
| F2 | Chat with streaming answers | First token appears while the answer is generated; sources listed with document, page and knowledge base |
| F3 | Private documents | Upload, list, delete. Only the owner can ever retrieve them |
| F4 | Summarise a document | "Summarise <doc>" works for documents longer than the model context (map-reduce) |
| F5 | Chat threads and memory | Follow-ups resolve pronouns ("what's the deadline in it?"); threads persist across restarts |
| F6 | Web-search permission | When the knowledge bases can't answer, a prompt shows the exact query with **Always allow / Allow once / Deny**. "Always allow" is saved and can be revoked in settings |
| F7 | Honest refusal | If nothing relevant is found and web search is denied or off: "I couldn't find this in your documents." No guessing |

## Examples

1. **Global KB.** "What is the minimum attendance to sit for exams?" → "75%, with up to 10% condonation on medical grounds." `[🌐 Academic Rules 2026, p.4]`
2. **Private KB and isolation.** Prof. Mehta uploads `SE-AIML Unit Test 1 Marks.pdf` and asks "Who scored below 10?" → answer from her file `[🔒 Unit Test 1 Marks, p.1]`. Prof. Shah asks the same → "I couldn't find this in your documents."
3. **Web permission.** "What are the latest AICTE internship credit rules?" → nothing relevant in either KB → prompt: `Search the web for: "AICTE internship credit guidelines 2026"` [Always allow] [Allow once] [Deny] → answer marked `[🔎 Web: aicte-india.org]`.
4. **Memory and summary.** "Summarise the exam circular" → 5-point summary. Then "What's the deadline in it?" → "Exam form submission closes on 15 Dec." `[🌐 ESE Circular, p.2]`

## UI requirements (Ganesh, 2026-11-23)
Reference: the Gemini web app layout (dark theme, left sidebar, centred conversation, rounded input bar). Build in Phase 8; take further inspiration from current AI chat apps (Gemini, Claude, ChatGPT, Perplexity) and cherry-pick the best components, but these points are fixed:

1. **Input bar:** no model picker and no microphone. A **send** button on the right (a stop button while an answer streams).
2. **"+" button** at the left of the input bar opens a drawer with:
   - **Upload files** (PDF, DOCX; into the current project if the chat is in one, else the private KB).
   - **Effort slider:** Low / Medium / High (ADR-025), like Claude's effort control.
3. **Left sidebar**, top to bottom:
   - **New chat**
   - **New project** (Gemini's "New notebook", named "Project" here), followed by the list of projects
   - **Conversations** (recent chats, newest first; pin, rename, delete)
4. **Profile and Settings** fixed at the bottom of the sidebar (avatar, name, role; settings gear), like the reference. The sidebar's top actions and bottom profile stay fixed; only the conversation and project lists scroll.
5. Source chips under each answer (document, page, Global / Private / Project / Web), streaming text, and the permission prompt (Phase 6) inline in the conversation.
6. Responsive: the sidebar collapses to a drawer on narrow screens; dark and light themes.

## Non-functional requirements

| Area | Requirement |
|---|---|
| Privacy | Runtime outbound traffic limited to approved web search queries (see SECURITY.md) |
| Isolation | Zero cross-user leaks in the automated isolation test |
| Hardware | Runs on a laptop with RTX 4050 (6 GB VRAM) and 14 GB RAM |
| Latency **targets** (to be measured, not claims) | Cache hit < 100 ms; search + rerank < 500 ms; first token < 3 s |
| Reliability | Uploads never block chat; failed ingestion reports a reason |
| Quality | Tracked in EVALUATION.md: retrieval metrics, RAGAS, false-refusal rate |
