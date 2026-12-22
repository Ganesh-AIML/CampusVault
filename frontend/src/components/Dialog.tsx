import { useEffect, useId, useRef, useState } from 'react'
import type { ReactNode } from 'react'

// Native <dialog> gives focus trapping, Esc to close and an inert background for free.
interface DialogProps {
  title: string
  children: ReactNode
  onClose: () => void
  actions: ReactNode
  onSubmit?: () => void
}

export function Dialog({ title, children, onClose, actions, onSubmit }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  useEffect(() => {
    const el = ref.current
    if (el && !el.open) {
      if (typeof el.showModal === 'function') el.showModal()
      else el.setAttribute('open', '')
    }
  }, [])
  return (
    <dialog
      ref={ref}
      className="dialog"
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
    >
      <form
        method="dialog"
        onSubmit={(e) => {
          e.preventDefault()
          onSubmit?.()
        }}
      >
        <h2 id={titleId} className="dialog-title">
          {title}
        </h2>
        <div className="dialog-body">{children}</div>
        <div className="dialog-actions">{actions}</div>
      </form>
    </dialog>
  )
}

export function ConfirmDialog({
  title,
  message,
  confirmLabel = 'Delete',
  danger = true,
  onConfirm,
  onClose,
}: {
  title: string
  message: ReactNode
  confirmLabel?: string
  danger?: boolean
  onConfirm: () => void | Promise<void>
  onClose: () => void
}) {
  const [busy, setBusy] = useState(false)
  return (
    <Dialog
      title={title}
      onClose={onClose}
      onSubmit={async () => {
        setBusy(true)
        try {
          await onConfirm()
        } finally {
          setBusy(false)
          onClose()
        }
      }}
      actions={
        <>
          <button type="button" className="btn" onClick={onClose} autoFocus>
            Cancel
          </button>
          <button type="submit" className={danger ? 'btn btn-danger' : 'btn btn-primary'} disabled={busy}>
            {confirmLabel}
          </button>
        </>
      }
    >
      <p>{message}</p>
    </Dialog>
  )
}

export function PromptDialog({
  title,
  label,
  initial = '',
  submitLabel = 'Save',
  onSubmit,
  onClose,
}: {
  title: string
  label: string
  initial?: string
  submitLabel?: string
  onSubmit: (value: string) => Promise<void>
  onClose: () => void
}) {
  const [value, setValue] = useState(initial)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const inputId = useId()
  return (
    <Dialog
      title={title}
      onClose={onClose}
      onSubmit={async () => {
        if (!value.trim()) return
        setBusy(true)
        setError(null)
        try {
          await onSubmit(value.trim())
          onClose()
        } catch (err) {
          setError(err instanceof Error ? err.message : 'Failed')
        } finally {
          setBusy(false)
        }
      }}
      actions={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn btn-primary" disabled={busy || !value.trim()}>
            {submitLabel}
          </button>
        </>
      }
    >
      <label htmlFor={inputId} className="field-label">
        {label}
      </label>
      <input
        id={inputId}
        className="input"
        value={value}
        maxLength={200}
        autoFocus
        onChange={(e) => setValue(e.target.value)}
      />
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </Dialog>
  )
}
