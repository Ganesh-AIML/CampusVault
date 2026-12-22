import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '../api/client'
import { threads as threadsApi } from '../api/endpoints'
import type { Decision, Effort, Route, Source, StoredMessage } from '../api/types'
import { readSSE } from '../lib/sse'

export interface PermissionState {
  requestId: string
  query: string
  decision?: Decision
  busy?: boolean
}

export interface ChatMessage {
  key: string
  role: 'user' | 'assistant'
  content: string
  sources: Source[]
  route?: Route | null
  latencyMs?: number
  cacheHit?: boolean
  streaming?: boolean
  stopped?: boolean
  error?: string
  permission?: PermissionState
}

interface Options {
  threadId: string | undefined
  projectId: string | undefined
  /** Called once when the first send creates the thread (lazy creation). */
  onThreadCreated?: (id: string) => void
  /** Called when a turn finishes, e.g. to refresh the sidebar titles. */
  onTurnSettled?: () => void
}

let counter = 0
const newKey = () => `m${Date.now().toString(36)}${(counter++).toString(36)}`

const fromStored = (m: StoredMessage): ChatMessage => ({
  key: m.id,
  role: m.role,
  content: m.content,
  sources: m.sources ?? [],
  route: m.route,
})

const parse = (data: string): Record<string, unknown> => {
  try {
    const v: unknown = JSON.parse(data)
    return v && typeof v === 'object' ? (v as Record<string, unknown>) : {}
  } catch {
    return {}
  }
}

/** Chat state for one thread: history, streaming answers, stop, and web-permission replies. */
export function useChat({ threadId, projectId, onThreadCreated, onTurnSettled }: Options) {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [busy, setBusy] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)
  const threadRef = useRef<string | undefined>(undefined)
  const abortRef = useRef<AbortController | null>(null)
  const createdRef = useRef<string | undefined>(undefined)

  const patch = useCallback((key: string, fn: (m: ChatMessage) => Partial<ChatMessage>) => {
    setMessages((ms) => ms.map((m) => (m.key === key ? { ...m, ...fn(m) } : m)))
  }, [])

  // Switching threads: load history, unless the change is the thread we just created ourselves.
  useEffect(() => {
    if (threadId !== undefined && threadId === createdRef.current) return
    createdRef.current = undefined
    abortRef.current?.abort()
    threadRef.current = threadId
    setMessages([])
    setLoadError(null)
    setBusy(false)
    if (!threadId) return
    let live = true
    threadsApi
      .messages(threadId)
      .then((ms) => live && setMessages(ms.map(fromStored)))
      .catch((err: unknown) => {
        if (live) setLoadError(err instanceof ApiError ? err.message : 'Could not load this chat')
      })
    return () => {
      live = false
    }
  }, [threadId])

  useEffect(() => () => abortRef.current?.abort(), [])

  /** Read one SSE response into the assistant message `key`. */
  const consume = useCallback(
    async (key: string, open: (signal: AbortSignal) => Promise<Response>) => {
      const controller = new AbortController()
      abortRef.current = controller
      setBusy(true)
      patch(key, () => ({ streaming: true, error: undefined, stopped: false }))
      try {
        const res = await open(controller.signal)
        for await (const ev of readSSE(res)) {
          const data = parse(ev.data)
          switch (ev.event) {
            case 'route':
              patch(key, () => ({ route: String(data.route ?? '') }))
              break
            case 'token':
              patch(key, (m) => ({ content: m.content + String(data.text ?? '') }))
              break
            case 'sources': {
              const list: unknown = JSON.parse(ev.data)
              patch(key, () => ({ sources: Array.isArray(list) ? (list as Source[]) : [] }))
              break
            }
            case 'permission_request':
              patch(key, () => ({
                permission: { requestId: String(data.request_id), query: String(data.query ?? '') },
              }))
              break
            case 'done':
              patch(key, () => ({
                latencyMs: typeof data.latency_ms === 'number' ? data.latency_ms : undefined,
                cacheHit: Boolean(data.cache_hit),
              }))
              break
            case 'error':
              patch(key, () => ({ error: String(data.message ?? 'Something went wrong.') }))
              break
          }
        }
      } catch (err) {
        if (controller.signal.aborted) {
          patch(key, () => ({ stopped: true }))
        } else {
          const message = err instanceof ApiError ? err.message : 'The answer was interrupted.'
          patch(key, () => ({ error: message }))
        }
      } finally {
        patch(key, () => ({ streaming: false }))
        if (abortRef.current === controller) abortRef.current = null
        setBusy(false)
        onTurnSettled?.()
      }
    },
    [patch, onTurnSettled],
  )

  const send = useCallback(
    async (content: string, effort: Effort) => {
      const text = content.trim()
      if (!text || abortRef.current) return
      const answerKey = newKey()
      setMessages((ms) => [
        ...ms.map((m) =>
          // a new message while a permission request is open counts as deny on the server
          m.permission && !m.permission.decision
            ? { ...m, permission: { ...m.permission, decision: 'deny' as const } }
            : m,
        ),
        { key: newKey(), role: 'user', content: text, sources: [] },
        { key: answerKey, role: 'assistant', content: '', sources: [], streaming: true },
      ])
      await consume(answerKey, async (signal) => {
        let id = threadRef.current
        if (!id) {
          const t = await threadsApi.create(projectId ? { project_id: projectId } : {})
          if (signal.aborted) throw new DOMException('Aborted', 'AbortError')
          id = t.id
          threadRef.current = id
          createdRef.current = id
          onThreadCreated?.(id)
        }
        return threadsApi.send(id, text, effort, signal)
      })
    },
    [consume, projectId, onThreadCreated],
  )

  const answerPermission = useCallback(
    async (key: string, decision: Decision) => {
      const msg = messages.find((m) => m.key === key)
      const id = threadRef.current
      if (!msg?.permission || msg.permission.decision || !id || abortRef.current) return
      const requestId = msg.permission.requestId
      patch(key, (m) => ({ permission: { ...m.permission!, decision, busy: true } }))
      await consume(key, (signal) => threadsApi.permission(id, requestId, decision, signal))
      patch(key, (m) => ({ permission: m.permission && { ...m.permission, busy: false } }))
    },
    [messages, patch, consume],
  )

  const stop = useCallback(() => abortRef.current?.abort(), [])

  return { messages, busy, loadError, send, stop, answerPermission }
}
