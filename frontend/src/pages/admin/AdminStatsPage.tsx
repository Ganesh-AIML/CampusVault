import { useEffect, useState } from 'react'
import { ApiError } from '../../api/client'
import { admin } from '../../api/endpoints'
import type { AdminStats } from '../../api/types'

function Tile({ label, value, hint }: { label: string; value: string | number; hint?: string }) {
  return (
    <div className="tile">
      <div className="tile-value">{value}</div>
      <div className="tile-label">{label}</div>
      {hint && <div className="tile-hint">{hint}</div>}
    </div>
  )
}

function Breakdown({ title, data }: { title: string; data: Record<string, number> }) {
  const entries = Object.entries(data).sort((a, b) => b[1] - a[1])
  const max = Math.max(1, ...entries.map(([, n]) => n))
  return (
    <section className="card" aria-label={title}>
      <h2>{title}</h2>
      {entries.length === 0 ? (
        <p className="empty">No data yet.</p>
      ) : (
        <ul className="bars">
          {entries.map(([k, n]) => (
            <li key={k}>
              <span className="bar-label">{k}</span>
              <span className="bar-track" aria-hidden="true">
                <span className="bar-fill" style={{ width: `${(n / max) * 100}%` }} />
              </span>
              <span className="bar-value">{n}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

/** Aggregate counts only: the admin never sees question or answer text (PRD A4). */
export function AdminStatsPage() {
  const [stats, setStats] = useState<AdminStats | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    admin
      .stats()
      .then(setStats)
      .catch((e: unknown) => setError(e instanceof ApiError ? e.message : 'Could not load stats'))
  }, [])

  return (
    <div className="page">
      <header className="page-head">
        <h1>Usage stats</h1>
      </header>
      <p className="muted">Counts and latencies only. No question or answer text is stored for admins.</p>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {stats && (
        <>
          <div className="tiles">
            <Tile label="Faculty accounts" value={stats.users.faculty} hint={`${stats.users.disabled} disabled`} />
            <Tile label="Questions, last 7 days" value={stats.queries.last_7_days} />
            <Tile label="Cache hit rate" value={`${Math.round(stats.queries.cache_hit_rate * 100)}%`} />
            <Tile
              label="Median latency"
              value={stats.queries.p50_latency_ms == null ? '-' : `${(stats.queries.p50_latency_ms / 1000).toFixed(1)} s`}
            />
            <Tile label="Global documents" value={stats.documents.global} />
            <Tile label="Private documents" value={stats.documents.private} />
            <Tile label="Project documents" value={stats.documents.project} />
          </div>
          <div className="grid-2">
            <Breakdown title="Questions by route" data={stats.queries.by_route} />
            <Breakdown title="Documents by status" data={stats.documents.by_status} />
          </div>
        </>
      )}
    </div>
  )
}
