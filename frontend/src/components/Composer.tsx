import { useCallback, useEffect, useId, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import { ApiError } from '../api/client'
import { documents as documentsApi, projects as projectsApi } from '../api/endpoints'
import type { DocStatus, Effort } from '../api/types'
import { EFFORT_HINT, EFFORT_LABEL, EFFORTS, readEffort, saveEffort } from '../lib/effort'
import { isSettled, POLL_MS } from '../state/useDocuments'
import { IconClose, IconPlus, IconSend, IconStop, IconUpload } from './Icons'

interface Upload {
  key: string
  id?: string
  name: string
  status: DocStatus | 'uploading'
  error?: string | null
}

export function Composer({
  busy,
  projectId,
  onSend,
  onStop,
  placeholder = 'Ask about college rules or your documents',
}: {
  busy: boolean
  projectId?: string
  onSend: (text: string, effort: Effort) => void
  onStop: () => void
  placeholder?: string
}) {
  const [text, setText] = useState('')
  const [effort, setEffort] = useState<Effort>(readEffort)
  const [open, setOpen] = useState(false)
  const [uploads, setUploads] = useState<Upload[]>([])
  const textRef = useRef<HTMLTextAreaElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const plusRef = useRef<HTMLButtonElement>(null)
  const drawerRef = useRef<HTMLDivElement>(null)
  const drawerId = useId()
  const effortId = useId()

  // close the drawer on outside click or Esc
  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => {
      const t = e.target as Node
      if (!drawerRef.current?.contains(t) && !plusRef.current?.contains(t)) setOpen(false)
    }
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false)
        plusRef.current?.focus()
      }
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  // grow the textarea with its content, up to a cap set in CSS
  useEffect(() => {
    const el = textRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight}px`
  }, [text])

  // poll upload statuses until every upload is ready or failed
  const pendingIds = uploads.filter((u) => u.id && !isSettled(u.status)).map((u) => u.id!)
  const pendingKey = pendingIds.join(',')
  const poll = useCallback(async () => {
    try {
      const list = projectId ? await projectsApi.documents(projectId) : await documentsApi.list()
      setUploads((us) =>
        us.map((u) => {
          const d = list.find((x) => x.id === u.id)
          return d ? { ...u, status: d.status, error: d.error } : u
        }),
      )
    } catch {
      // try again next tick
    }
  }, [projectId])
  useEffect(() => {
    if (!pendingKey) return
    const t = window.setInterval(() => void poll(), POLL_MS)
    return () => window.clearInterval(t)
  }, [pendingKey, poll])

  const chooseEffort = (e: Effort) => {
    setEffort(e)
    saveEffort(e)
  }

  const submit = () => {
    if (busy || !text.trim()) return
    onSend(text, effort)
    setText('')
  }

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      submit()
    }
  }

  const uploadFiles = async (files: FileList | null) => {
    if (!files) return
    setOpen(false)
    for (const file of Array.from(files)) {
      const key = `${file.name}-${Date.now()}-${Math.random()}`
      setUploads((us) => [...us, { key, name: file.name, status: 'uploading' }])
      try {
        const q = projectId ? await projectsApi.upload(projectId, file) : await documentsApi.upload(file)
        setUploads((us) => us.map((u) => (u.key === key ? { ...u, id: q.id, status: q.status } : u)))
      } catch (err) {
        const message = err instanceof ApiError ? err.message : 'Upload failed'
        setUploads((us) => us.map((u) => (u.key === key ? { ...u, status: 'failed', error: message } : u)))
      }
    }
    if (fileRef.current) fileRef.current.value = ''
  }

  const effortIndex = EFFORTS.indexOf(effort)

  return (
    <div className="composer-wrap">
      {uploads.length > 0 && (
        <ul className="uploads" aria-label="Uploads">
          {uploads.map((u) => (
            <li key={u.key} className={`upload upload-${u.status}`} title={u.error ?? undefined}>
              <span className="upload-name">{u.name}</span>
              <span className="upload-status">
                {u.status === 'failed' && u.error ? `failed: ${u.error}` : u.status}
              </span>
              {isSettled(u.status) && (
                <button
                  type="button"
                  className="icon-btn icon-btn-sm"
                  aria-label={`Dismiss ${u.name}`}
                  onClick={() => setUploads((us) => us.filter((x) => x.key !== u.key))}
                >
                  <IconClose />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        <div className="composer-plus">
          <button
            ref={plusRef}
            type="button"
            className="icon-btn"
            aria-label="Add files and options"
            aria-haspopup="dialog"
            aria-expanded={open}
            aria-controls={drawerId}
            onClick={() => setOpen((o) => !o)}
          >
            <IconPlus />
          </button>
          {open && (
            <div ref={drawerRef} id={drawerId} className="drawer" role="dialog" aria-label="Options">
              <button type="button" className="drawer-item" onClick={() => fileRef.current?.click()} autoFocus>
                <IconUpload />
                <span>
                  Upload files
                  <small>{projectId ? 'PDF or DOCX, into this project' : 'PDF or DOCX, into your private documents'}</small>
                </span>
              </button>
              <div className="drawer-sep" />
              <div className="effort">
                <label htmlFor={effortId} className="effort-label">
                  Effort <strong>{EFFORT_LABEL[effort]}</strong>
                </label>
                <input
                  id={effortId}
                  type="range"
                  min={0}
                  max={2}
                  step={1}
                  value={effortIndex}
                  aria-valuetext={EFFORT_LABEL[effort]}
                  onChange={(e) => chooseEffort(EFFORTS[Number(e.target.value)] ?? 'medium')}
                />
                <div className="effort-ticks" aria-hidden="true">
                  {EFFORTS.map((e) => (
                    <span key={e} className={e === effort ? 'on' : undefined}>
                      {EFFORT_LABEL[e]}
                    </span>
                  ))}
                </div>
                <p className="effort-hint">{EFFORT_HINT[effort]}</p>
              </div>
            </div>
          )}
          <input
            ref={fileRef}
            type="file"
            accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            multiple
            hidden
            data-testid="file-input"
            onChange={(e) => void uploadFiles(e.target.files)}
          />
        </div>
        <textarea
          ref={textRef}
          className="composer-input"
          rows={1}
          value={text}
          placeholder={placeholder}
          aria-label="Message"
          maxLength={4000}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
        />
        {effort !== 'medium' && (
          <span className="effort-pill" title="Effort">
            {EFFORT_LABEL[effort]}
          </span>
        )}
        {busy ? (
          <button type="button" className="send-btn stop" aria-label="Stop answer" onClick={onStop}>
            <IconStop />
          </button>
        ) : (
          <button type="submit" className="send-btn" aria-label="Send message" disabled={!text.trim()}>
            <IconSend />
          </button>
        )}
      </form>
      <p className="composer-foot">Answers come from your college and private documents, and can be wrong. Check the sources.</p>
    </div>
  )
}
