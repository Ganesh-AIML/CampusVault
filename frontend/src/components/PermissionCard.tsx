import type { Decision } from '../api/types'
import type { PermissionState } from '../state/useChat'

const LABEL: Record<Decision, string> = {
  always: 'Web search always allowed',
  once: 'Web search allowed once',
  deny: 'Web search denied',
}

/** Inline card (Phase 6, ADR-026): shows the exact, PII-scrubbed query before it leaves. */
export function PermissionCard({
  permission,
  disabled,
  onDecide,
}: {
  permission: PermissionState
  disabled: boolean
  onDecide: (d: Decision) => void
}) {
  const decided = permission.decision
  return (
    <section className="permission" aria-label="Web search permission">
      <p className="permission-lead">
        <span aria-hidden="true">🌐</span> I couldn't find this in your documents. Search the web for:
      </p>
      <p className="permission-query">"{permission.query}"</p>
      <p className="permission-note">Only this query is sent. Your documents and chat stay on this machine.</p>
      {decided ? (
        <p className="permission-done" role="status">
          {LABEL[decided]}
        </p>
      ) : (
        <div className="permission-actions">
          <button type="button" className="btn" disabled={disabled} onClick={() => onDecide('always')}>
            Always allow
          </button>
          <button
            type="button"
            className="btn btn-primary"
            disabled={disabled}
            onClick={() => onDecide('once')}
          >
            Allow once
          </button>
          <button type="button" className="btn btn-ghost" disabled={disabled} onClick={() => onDecide('deny')}>
            Deny
          </button>
        </div>
      )}
    </section>
  )
}
