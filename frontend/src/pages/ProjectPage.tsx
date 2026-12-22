import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import { projects as projectsApi, threads as threadsApi } from '../api/endpoints'
import type { Thread } from '../api/types'
import { ConfirmDialog, PromptDialog } from '../components/Dialog'
import { DocumentTable } from '../components/DocumentTable'
import { IconEdit, IconTrash } from '../components/Icons'
import { useAppData } from '../state/appData'
import { useDocuments } from '../state/useDocuments'

export function ProjectPage() {
  const { projectId = '' } = useParams()
  const navigate = useNavigate()
  const { projects, refreshProjects, refreshThreads } = useAppData()
  const project = projects.find((p) => p.id === projectId)
  const [chats, setChats] = useState<Thread[]>([])
  const [chatError, setChatError] = useState<string | null>(null)
  const [renaming, setRenaming] = useState(false)
  const [deleting, setDeleting] = useState(false)

  const loader = useCallback(() => projectsApi.documents(projectId), [projectId])
  const docs = useDocuments(projectId ? loader : null)

  useEffect(() => {
    let live = true
    threadsApi
      .list(projectId)
      .then((ts) => live && setChats(ts.filter((t) => t.project_id === projectId || t.project_id === undefined)))
      .catch((err: unknown) => live && setChatError(err instanceof ApiError ? err.message : 'Could not load chats'))
    return () => {
      live = false
    }
  }, [projectId])

  if (!project) {
    return (
      <div className="page">
        <p className="muted">{projects.length ? 'Project not found.' : 'Loading...'}</p>
      </div>
    )
  }

  return (
    <div className="page">
      <header className="page-head">
        <h1>
          <span aria-hidden="true">📁</span> {project.name}
        </h1>
        <div className="page-actions">
          <button type="button" className="btn" onClick={() => setRenaming(true)}>
            <IconEdit /> Rename
          </button>
          <button type="button" className="btn btn-danger-ghost" onClick={() => setDeleting(true)}>
            <IconTrash /> Delete
          </button>
        </div>
      </header>

      <Link to={`/c?project=${project.id}`} className="btn btn-primary new-in-project">
        <IconEdit /> New chat in this project
      </Link>

      <section className="card" aria-labelledby="pchats">
        <h2 id="pchats">Chats</h2>
        {chatError && (
          <p className="form-error" role="alert">
            {chatError}
          </p>
        )}
        {chats.length === 0 ? (
          <p className="empty">No chats in this project yet.</p>
        ) : (
          <ul className="link-list">
            {chats.map((t) => (
              <li key={t.id}>
                <Link to={`/c/${t.id}`}>{t.title}</Link>
                <span className="muted">{new Date(t.updated_at).toLocaleDateString()}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="card" aria-labelledby="pfiles">
        <h2 id="pfiles">Files</h2>
        <p className="muted">Chats in this project search these files, plus the college and your private documents.</p>
        <DocumentTable
          {...docs}
          emptyText="No files in this project yet."
          onUpload={(f) => projectsApi.upload(project.id, f)}
          onDelete={(id) => projectsApi.removeDocument(project.id, id)}
        />
      </section>

      {renaming && (
        <PromptDialog
          title="Rename project"
          label="Project name"
          initial={project.name}
          onClose={() => setRenaming(false)}
          onSubmit={async (name) => {
            await projectsApi.rename(project.id, name)
            await refreshProjects()
          }}
        />
      )}
      {deleting && (
        <ConfirmDialog
          title="Delete project?"
          message={`"${project.name}" will be deleted with all its chats and files. This cannot be undone.`}
          onClose={() => setDeleting(false)}
          onConfirm={async () => {
            await projectsApi.remove(project.id)
            await Promise.all([refreshProjects(), refreshThreads()])
            navigate('/c')
          }}
        />
      )}
    </div>
  )
}
