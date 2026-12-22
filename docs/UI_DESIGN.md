# UI Design (Phase 8)

The fixed requirements are in [PRD.md](PRD.md) "UI requirements". This file records the short design study and the tokens the frontend (`frontend/src/styles.css`) uses.

## Design study (2026-12-22)

Looked at the current Gemini, Claude, ChatGPT and Perplexity web apps and recent write-ups on chat UI patterns (citations matter most where accuracy matters; suggestion chips help a blank start; generation states need to be visible).

| Element | Taken from | How it appears here |
|---|---|---|
| Dark shell, left sidebar, centred column (max 760 px), pill-shaped input bar | Gemini | Overall layout; dark by default |
| Gradient greeting "Hello, Asha" and suggestion cards on an empty chat | Gemini | Empty state with four sample questions |
| Fixed sidebar head (New chat, New project) and fixed profile + settings foot; only the lists scroll | Gemini, ChatGPT | `.sidebar-head` / `.sidebar-scroll` / `.sidebar-foot` |
| Collapsible sidebar; off-canvas drawer with scrim on narrow screens | ChatGPT, Gemini | Menu button in the top bar; Esc closes |
| "+" button with a small popover: upload and an effort slider | Claude | Low / Medium / High, remembered locally |
| Send button that turns into a stop button while streaming | ChatGPT, Claude | Aborts the fetch (AbortController) |
| Numbered source chips under the answer and superscript citation markers that jump to them | Perplexity | `[1]` becomes a small superscript; chips show kb icon, title, page or web host |
| Streaming caret and "thinking" dots before the first token | ChatGPT, Gemini | Caret is a blinking block after the last rendered block |
| Inline permission card instead of a modal | Claude (tool approval) | Shows the exact scrubbed query; Always allow / Allow once / Deny |
| Projects grouping chats and files | Claude Projects, Gemini notebooks | Project page lists chats and files; chats in a project send `project_id` |
| Subtle per-answer footer | Perplexity | route · latency · cache hit |

Left out on purpose: model picker and microphone (PRD), share links (privacy), conversation rename (no API yet).

## Knowledge base icons

| kb | Icon | Label |
|---|---|---|
| global | 🏛 | College |
| private | 🔒 | Private |
| project | 📁 | Project |
| web | 🌐 | Web (shows the host, links open in a new tab with `noopener noreferrer`) |

## Tokens

| Token | Dark | Light |
|---|---|---|
| `--bg` | `#131314` | `#ffffff` |
| `--surface` (sidebar, input bar, cards) | `#1e1f20` | `#f0f4f9` |
| `--surface-2` / `--surface-3` | `#282a2c` / `#333537` | `#e9eef6` / `#dde3ea` |
| `--border` | `#3c4043` | `#c4c7c5` |
| `--text` / `--text-muted` | `#e3e3e3` / `#9aa0a6` | `#1f1f1f` / `#5f6368` |
| `--accent` (send, links, focus) | `#8ab4f8` | `#0b57d0` |
| `--danger` / `--success` / `--warning` | `#f28b82` / `#81c995` / `#fdd663` | `#b3261e` / `#146c2e` / `#8a5a00` |
| `--gradient` (brand mark, greeting, avatar) | `#4285f4 → #9b72cb → #d96570` | same |

Radii 8 / 12 / 20 px and pill; spacing scale 4, 8, 12, 16, 24, 32 px; sidebar 280 px; font Google Sans / Segoe UI / system-ui.

Theme: "System" (default) follows `prefers-color-scheme` and falls back to dark; Dark and Light can be forced in Settings (stored in `localStorage`, applied as `data-theme` on `<html>`).

## Accessibility

- Every icon button has an `aria-label`; focus rings use `--focus`; `prefers-reduced-motion` disables animation.
- Enter sends, Shift+Enter adds a newline (IME composition is respected).
- Dialogs are native `<dialog>` (focus trap, Esc). The "+" popover closes on Esc and outside click.
- The message list is an `aria-live="polite"` region; the effort slider exposes `aria-valuetext` (Low / Medium / High).
