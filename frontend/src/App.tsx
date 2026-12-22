import type { ReactNode } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import type { Role } from './api/types'
import { Layout } from './components/Layout'
import { AdminDocumentsPage } from './pages/admin/AdminDocumentsPage'
import { AdminStatsPage } from './pages/admin/AdminStatsPage'
import { AdminUsersPage } from './pages/admin/AdminUsersPage'
import { ChatPage } from './pages/ChatPage'
import { DocumentsPage } from './pages/DocumentsPage'
import { LoginPage } from './pages/LoginPage'
import { ProjectPage } from './pages/ProjectPage'
import { SettingsPage } from './pages/SettingsPage'
import { homeFor } from './lib/routes'
import { AppDataProvider } from './state/appData'
import { useAuth } from './state/auth'

/** Client-side guard for navigation only; the API enforces roles on every request. */
function RequireRole({ role, children }: { role: Role; children: ReactNode }) {
  const { user } = useAuth()
  if (!user) return null
  return user.role === role ? <>{children}</> : <Navigate to={homeFor(user.role)} replace />
}

function Protected() {
  const { user } = useAuth()
  const location = useLocation()
  if (user === undefined) {
    return (
      <div className="splash" role="status">
        Loading...
      </div>
    )
  }
  if (user === null) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  return (
    <AppDataProvider enabled={user.role === 'faculty'}>
      <Routes>
        <Route element={<Layout user={user} />}>
          <Route index element={<Navigate to={homeFor(user.role)} replace />} />
          {/* one route with an optional id, so creating the thread on first send keeps the page mounted */}
          <Route
            path="c/:threadId?"
            element={
              <RequireRole role="faculty">
                <ChatPage />
              </RequireRole>
            }
          />
          <Route
            path="p/:projectId"
            element={
              <RequireRole role="faculty">
                <ProjectPage />
              </RequireRole>
            }
          />
          <Route
            path="documents"
            element={
              <RequireRole role="faculty">
                <DocumentsPage />
              </RequireRole>
            }
          />
          <Route path="settings" element={<SettingsPage />} />
          <Route
            path="admin/stats"
            element={
              <RequireRole role="admin">
                <AdminStatsPage />
              </RequireRole>
            }
          />
          <Route
            path="admin/documents"
            element={
              <RequireRole role="admin">
                <AdminDocumentsPage />
              </RequireRole>
            }
          />
          <Route
            path="admin/users"
            element={
              <RequireRole role="admin">
                <AdminUsersPage />
              </RequireRole>
            }
          />
          <Route path="*" element={<Navigate to={homeFor(user.role)} replace />} />
        </Route>
      </Routes>
    </AppDataProvider>
  )
}

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/*" element={<Protected />} />
    </Routes>
  )
}
