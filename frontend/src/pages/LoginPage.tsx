import { useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { ApiError } from '../api/client'
import { homeFor } from '../lib/routes'
import { useAuth } from '../state/auth'

export function LoginPage() {
  const { user, login } = useAuth()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (user) return <Navigate to={homeFor(user.role)} replace />

  return (
    <div className="login">
      <form
        className="login-card"
        onSubmit={async (e) => {
          e.preventDefault()
          setBusy(true)
          setError(null)
          try {
            const u = await login(email, password)
            navigate(homeFor(u.role), { replace: true })
          } catch (err) {
            setError(err instanceof ApiError ? err.message : 'Wrong email or password')
          } finally {
            setBusy(false)
          }
        }}
      >
        <div className="login-brand">
          <span className="brand-mark" aria-hidden="true">
            ✦
          </span>
          <h1>CampusVault</h1>
          <p className="muted">Private AI assistant for TCET faculty</p>
        </div>
        <label className="field-label" htmlFor="email">
          Email
        </label>
        <input
          id="email"
          className="input"
          type="email"
          autoComplete="username"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
        <label className="field-label" htmlFor="password">
          Password
        </label>
        <input
          id="password"
          className="input"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" className="btn btn-primary btn-block" disabled={busy}>
          {busy ? 'Signing in...' : 'Sign in'}
        </button>
        <p className="login-note">Your documents and chats stay on the college server.</p>
      </form>
    </div>
  )
}
