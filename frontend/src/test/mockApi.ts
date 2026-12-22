import { vi } from 'vitest'
import type { User } from '../api/types'

export type Handler = (init: RequestInit & { url: string }) => Response | Promise<Response>

export const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

export const faculty: User = { id: 'u1', name: 'Prof. Asha Mehta', email: 'asha@example.edu', role: 'faculty' }
export const adminUser: User = { id: 'a1', name: 'Admin', email: 'admin@example.edu', role: 'admin' }

export const sseText = (events: [string, unknown][]) =>
  events.map(([e, d]) => `event: ${e}\ndata: ${JSON.stringify(d)}\n\n`).join('')

/**
 * An SSE response the test controls: push events, close, and it errors with AbortError when the
 * request's signal aborts (as real fetch does).
 */
export function controlledStream(signal?: AbortSignal | null) {
  const enc = new TextEncoder()
  let ctrl!: ReadableStreamDefaultController<Uint8Array>
  const body = new ReadableStream<Uint8Array>({
    start(c) {
      ctrl = c
    },
  })
  signal?.addEventListener('abort', () => {
    try {
      ctrl.error(new DOMException('The operation was aborted.', 'AbortError'))
    } catch {
      // already closed
    }
  })
  return {
    response: new Response(body, { headers: { 'Content-Type': 'text/event-stream' } }),
    push: (events: [string, unknown][]) => ctrl.enqueue(enc.encode(sseText(events))),
    close: () => ctrl.close(),
  }
}

export const sseResponse = (events: [string, unknown][]) =>
  new Response(sseText(events), { headers: { 'Content-Type': 'text/event-stream' } })

/** Install a fetch mock routed by "METHOD /path". Unknown routes return [] (GET) or 404. */
export function mockApi(routes: Record<string, Handler>, user: User | null = faculty) {
  const all: Record<string, Handler> = {
    'GET /api/auth/me': () => (user ? json(user) : json({ detail: { code: 'unauthorized', message: 'Not signed in' } }, 401)),
    'GET /api/projects': () => json([]),
    'GET /api/threads': () => json([]),
    ...routes,
  }
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
    const method = (init.method ?? 'GET').toUpperCase()
    const path = url.split('?')[0]
    const handler = all[`${method} ${url}`] ?? all[`${method} ${path}`]
    if (handler) return handler({ ...init, url })
    return method === 'GET' ? json([]) : json({ detail: { code: 'not_found', message: 'not found' } }, 404)
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

/** Calls to one route, with their parsed JSON bodies. */
export function callsTo(fetchMock: ReturnType<typeof mockApi>, method: string, path: string) {
  return fetchMock.mock.calls
    .filter(([u, i]) => String(u).split('?')[0] === path && ((i?.method ?? 'GET') as string).toUpperCase() === method)
    .map(([, i]) => (typeof i?.body === 'string' ? (JSON.parse(i.body) as Record<string, unknown>) : null))
}
