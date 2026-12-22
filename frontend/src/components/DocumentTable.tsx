import { useRef, useState } from 'react'
import { ApiError } from '../api/client'
import type { DocumentItem } from '../api/types'
import { ConfirmDialog } from './Dialog'
import { IconTrash, IconUpload } from './Icons'
import { StatusBadge } from './StatusBadge'

const size = (b: number) =>
  b < 1024 ? `${b} B` : b < 1048576 ? `${(b / 1024).toFixed(0)} KB` : `${(b / 1048576).toFixed(1)} MB`

/** Upload button + document table with status and delete (confirm). Used by every doc page. */
export function DocumentTable({
  items,
  loading,
  error,
  onUpload,
  onDelete,
  reload,
  emptyText,
  uploadLabel = 'Upload files',
}: {
  items: DocumentItem[]
  loading: boolean
  error: string | null
  onUpload: (file: File) => Promise<unknown>
  onDelete: (id: string) => Promise<unknown>
  reload: () => Promise<void>
  emptyText: string
  uploadLabel?: string
}) {
  const fileRef = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [toDelete, setToDelete] = useState<DocumentItem | null>(null)

  const upload = async (files: FileList | null) => {
    if (!files?.length) return
    setBusy(true)
    setActionError(null)
    try {
      for (const f of Array.from(files)) await onUpload(f)
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Upload failed')
    } finally {
      setBusy(false)
      if (fileRef.current) fileRef.current.value = ''
      await reload()
    }
  }

  return (
    <div className="doc-table">
      <div className="toolbar">
        <button type="button" className="btn btn-primary" disabled={busy} onClick={() => fileRef.current?.click()}>
          <IconUpload /> {busy ? 'Uploading...' : uploadLabel}
        </button>
        <span className="muted">PDF or DOCX</span>
        <input
          ref={fileRef}
          type="file"
          multiple
          hidden
          accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          onChange={(e) => void upload(e.target.files)}
        />
      </div>
      {(error || actionError) && (
        <p className="form-error" role="alert">
          {actionError ?? error}
        </p>
      )}
      {loading ? (
        <p className="muted">Loading...</p>
      ) : items.length === 0 ? (
        <p className="empty">{emptyText}</p>
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col">Status</th>
                <th scope="col">Pages</th>
                <th scope="col">Size</th>
                <th scope="col">Added</th>
                <th scope="col">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {items.map((d) => (
                <tr key={d.id}>
                  <td className="cell-name">{d.filename}</td>
                  <td>
                    <StatusBadge status={d.status} error={d.error} />
                    {d.status === 'failed' && d.error && <div className="cell-error">{d.error}</div>}
                  </td>
                  <td>{d.pages ?? '-'}</td>
                  <td>{size(d.size_bytes)}</td>
                  <td>{new Date(d.created_at).toLocaleDateString()}</td>
                  <td className="cell-actions">
                    <button
                      type="button"
                      className="icon-btn icon-btn-sm"
                      aria-label={`Delete ${d.filename}`}
                      onClick={() => setToDelete(d)}
                    >
                      <IconTrash />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {toDelete && (
        <ConfirmDialog
          title="Delete document?"
          message={`"${toDelete.filename}" and its index entries will be removed.`}
          onClose={() => setToDelete(null)}
          onConfirm={async () => {
            try {
              await onDelete(toDelete.id)
            } catch (err) {
              setActionError(err instanceof ApiError ? err.message : 'Delete failed')
            }
            await reload()
          }}
        />
      )}
    </div>
  )
}
