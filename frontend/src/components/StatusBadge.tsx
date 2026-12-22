import type { DocStatus } from '../api/types'

export function StatusBadge({ status, error }: { status: DocStatus | string; error?: string | null }) {
  return (
    <span className={`badge badge-${status}`} title={error ?? undefined}>
      {status === 'processing' || status === 'queued' ? <span className="spinner" aria-hidden="true" /> : null}
      {status}
    </span>
  )
}
