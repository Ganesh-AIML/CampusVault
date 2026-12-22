# CampusVault frontend

React 19 + Vite + strict TypeScript. Design notes: [../docs/UI_DESIGN.md](../docs/UI_DESIGN.md). API contract: [../docs/API.md](../docs/API.md).

## Commands (run from `frontend/`)

```powershell
npm ci              # install exact versions from package-lock.json
npm run dev         # http://127.0.0.1:5173, proxies /api to http://127.0.0.1:8000
npm run build       # type-check (tsc -b) and build into dist/
npm run preview     # serve dist/ on http://127.0.0.1:4173
npm run lint        # ESLint (typescript-eslint, react-hooks)
npm run test        # Vitest + Testing Library (jsdom, API mocked)
```

Start the backend first (see the root `CLAUDE.md`). The auth cookie is httpOnly and `SameSite=Strict`, so the UI must be served from the same origin as `/api`; in development the Vite proxy does that. Use `127.0.0.1`, not `localhost`.

## Layout

| Path | What |
|---|---|
| `src/api/` | `fetch` wrapper (`credentials: "same-origin"`, `{"detail": {code, message}}` errors), endpoint functions, types |
| `src/lib/sse.ts` | SSE parser for `POST` streams (chunk boundaries, CRLF, multi-line data) |
| `src/state/useChat.ts` | Chat state: lazy thread creation, streaming, stop, web permission |
| `src/components/` | Sidebar, Composer ("+" drawer, effort slider, send / stop), messages, source chips, permission card, dialogs |
| `src/pages/` | Login, chat, project, my documents, settings, admin (stats, global documents, users) |
| `src/styles.css` | Design tokens (CSS variables) and all styles; dark and light themes |
| `src/test/` | Component tests with a mocked `fetch` |

Role checks in the router only hide screens; the API enforces roles on every request.
