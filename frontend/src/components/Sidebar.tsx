import { useState } from 'react'
import { Link, NavLink, useNavigate, useParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import { projects as projectsApi, threads as threadsApi } from '../api/endpoints'
import type { Thread, User } from '../api/types'
import { useAppData } from '../state/appData'
import { ConfirmDialog, PromptDialog } from './Dialog'
import {
  IconChart,
  IconDoc,
  IconEdit,
  IconFolder,
  IconFolderPlus,
  IconPin,
  IconSettings,
  IconTrash,
  IconUsers,
} from './Icons'

const PIN_KEY = (uid: string) => `cv.pins.${uid}`
const readPins = (uid: string): string[] => {
  try {
    const v: unknown = JSON.parse(localStorage.getItem(PIN_KEY(uid)) ?? '[]')
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : []
  } catch {
    return []
  }
}

function Profile({ user, onNavigate }: { user: User; onNavigate: () => void }) {
  const initials = user.name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase())
    .join('')
  return (
    <div className="sidebar-foot">
      <div className="profile">
        <span className="avatar" aria-hidden="true">
          {initials || '?'}
        </span>
        <span className="profile-text">
          <span className="profile-name">{user.name}</span>
          <span className="profile-role">{user.role === 'admin' ? 'Admin' : 'Faculty'}</span>
        </span>
      </div>
      <NavLink to="/settings" className="icon-btn" aria-label="Settings" title="Settings" onClick={onNavigate}>
        <IconSettings />
      </NavLink>
    </div>
  )
}

function FacultyLists({ user, onNavigate }: { user: User; onNavigate: () => void }) {
  const { projects, threads, refreshThreads } = useAppData()
  const { threadId } = useParams()
  const navigate = useNavigate()
  const [pins, setPins] = useState<string[]>(() => readPins(user.id))
  const [toDelete, setToDelete] = useState<Thread | null>(null)

  const togglePin = (id: string) => {
    const next = pins.includes(id) ? pins.filter((p) => p !== id) : [id, ...pins]
    setPins(next)
    localStorage.setItem(PIN_KEY(user.id), JSON.stringify(next))
  }

  const chats = threads
    .filter((t) => !t.project_id)
    .sort((a, b) => Number(pins.includes(b.id)) - Number(pins.includes(a.id)))

  return (
    <>
      <nav className="side-section" aria-label="Projects">
        {projects.length > 0 && (
          <ul className="side-list">
            {projects.map((p) => (
              <li key={p.id}>
                <NavLink to={`/p/${p.id}`} className="side-item" onClick={onNavigate}>
                  <IconFolder />
                  <span className="side-item-text">{p.name}</span>
                </NavLink>
              </li>
            ))}
          </ul>
        )}
      </nav>
      <nav className="side-section" aria-labelledby="conv-heading">
        <h2 id="conv-heading" className="side-heading">
          Conversations
        </h2>
        {chats.length === 0 ? (
          <p className="side-empty">No conversations yet</p>
        ) : (
          <ul className="side-list">
            {chats.map((t) => {
              const pinned = pins.includes(t.id)
              return (
                <li key={t.id} className="side-row">
                  <NavLink
                    to={`/c/${t.id}`}
                    className="side-item"
                    onClick={onNavigate}
                    aria-current={t.id === threadId ? 'page' : undefined}
                  >
                    {pinned && (
                      <span className="pin-mark" aria-label="Pinned">
                        <IconPin />
                      </span>
                    )}
                    <span className="side-item-text">{t.title}</span>
                  </NavLink>
                  <span className="side-actions">
                    <button
                      type="button"
                      className="icon-btn icon-btn-sm"
                      aria-label={pinned ? `Unpin ${t.title}` : `Pin ${t.title}`}
                      onClick={() => togglePin(t.id)}
                    >
                      <IconPin />
                    </button>
                    <button
                      type="button"
                      className="icon-btn icon-btn-sm"
                      aria-label={`Delete ${t.title}`}
                      onClick={() => setToDelete(t)}
                    >
                      <IconTrash />
                    </button>
                  </span>
                </li>
              )
            })}
          </ul>
        )}
      </nav>
      {toDelete && (
        <ConfirmDialog
          title="Delete conversation?"
          message={`"${toDelete.title}" and its messages will be deleted.`}
          onClose={() => setToDelete(null)}
          onConfirm={async () => {
            await threadsApi.remove(toDelete.id)
            await refreshThreads()
            if (toDelete.id === threadId) navigate('/c')
          }}
        />
      )}
    </>
  )
}

export function Sidebar({ user, onNavigate }: { user: User; onNavigate: () => void }) {
  const { refreshProjects } = useAppData()
  const navigate = useNavigate()
  const [creating, setCreating] = useState(false)
  const isAdmin = user.role === 'admin'

  return (
    <div className="sidebar-inner">
      <div className="sidebar-head">
        <Link to="/" className="brand" onClick={onNavigate}>
          <span className="brand-mark" aria-hidden="true">
            ✦
          </span>
          CampusVault
        </Link>
        {!isAdmin && (
          <>
            <NavLink to="/c" end className="side-action" onClick={onNavigate}>
              <IconEdit />
              New chat
            </NavLink>
            <button type="button" className="side-action" onClick={() => setCreating(true)}>
              <IconFolderPlus />
              New project
            </button>
          </>
        )}
      </div>
      <div className="sidebar-scroll">
        {isAdmin ? (
          <nav className="side-section" aria-label="Admin">
            <ul className="side-list">
              <li>
                <NavLink to="/admin/stats" className="side-item" onClick={onNavigate}>
                  <IconChart />
                  <span className="side-item-text">Usage stats</span>
                </NavLink>
              </li>
              <li>
                <NavLink to="/admin/documents" className="side-item" onClick={onNavigate}>
                  <IconDoc />
                  <span className="side-item-text">Global documents</span>
                </NavLink>
              </li>
              <li>
                <NavLink to="/admin/users" className="side-item" onClick={onNavigate}>
                  <IconUsers />
                  <span className="side-item-text">Faculty accounts</span>
                </NavLink>
              </li>
            </ul>
          </nav>
        ) : (
          <>
            <FacultyLists user={user} onNavigate={onNavigate} />
            <nav className="side-section" aria-label="Library">
              <ul className="side-list">
                <li>
                  <NavLink to="/documents" className="side-item" onClick={onNavigate}>
                    <IconDoc />
                    <span className="side-item-text">My documents</span>
                  </NavLink>
                </li>
              </ul>
            </nav>
          </>
        )}
      </div>
      <Profile user={user} onNavigate={onNavigate} />
      {creating && (
        <PromptDialog
          title="New project"
          label="Project name"
          submitLabel="Create"
          onClose={() => setCreating(false)}
          onSubmit={async (name) => {
            try {
              const p = await projectsApi.create(name)
              await refreshProjects()
              onNavigate()
              navigate(`/p/${p.id}`)
            } catch (err) {
              throw err instanceof ApiError ? err : new Error('Could not create the project')
            }
          }}
        />
      )}
    </div>
  )
}
