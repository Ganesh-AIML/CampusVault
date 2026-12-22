import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '../api/client'
import type { DocumentItem } from '../api/types'

export const POLL_MS = 2000
export const isSettled = (s: string) => s === 'ready' || s === 'failed'

/**
 * Loads a document list and polls it while any item is queued or processing, so statuses move
 * to ready / failed without a page reload. `loader` must be stable (useCallback).
 */
export function useDocuments(loader: (() => Promise<DocumentItem[]>) | null) {
  const [items, setItems] = useState<DocumentItem[]>([])
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const timer = useRef<number | undefined>(undefined)

  const reload = useCallback(async () => {
    if (!loader) return
    try {
      const list = await loader()
      setItems(list)
      setError(null)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not load documents')
    } finally {
      setLoading(false)
    }
  }, [loader])

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void reload()
  }, [reload])

  const pending = items.some((d) => !isSettled(d.status))
  useEffect(() => {
    if (!pending) return
    timer.current = window.setInterval(() => void reload(), POLL_MS)
    return () => window.clearInterval(timer.current)
  }, [pending, reload])

  return { items, error, loading, reload }
}
