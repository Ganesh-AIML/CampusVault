import { useCallback, useEffect, useState } from 'react'
import { ApiError } from '../../api/client'
import { admin } from '../../api/endpoints'
import type { AdminUser } from '../../api/types'
import { ConfirmDialog, Dialog } from '../../components/Dialog'

interface Secret {
  email: string
  password: string
}

function TempPassword({ secret, onClose }: { secret: Secret; onClose: () => void }) {
  const [copied, setCopied] = useState(false)
  return (
    <Dialog
      title="Temporary password"
      onClose={onClose}
      onSubmit={onClose}
      actions={
        <button type="submit" className="btn btn-primary">
          Done
        </button>
      }
    >
      <p>
        Give this password to <strong>{secret.email}</strong>. It is shown only once.
      </p>
      <div className="secret">
        <code data-testid="temp-password">{secret.password}</code>
        <button
          type="button"
          className="btn"
          onClick={async () => {
            await navigator.clipboard?.writeText(secret.password).catch(() => undefined)
            setCopied(true)
          }}
        >
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
    </Dialog>
  )
}

export function AdminUsersPage() {
  const [users, setUsers] = useState<AdminUser[]>([])
  const [error, setError] = useState<string | null>(null)
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [secret, setSecret] = useState<Secret | null>(null)
  const [resetting, setResetting] = useState<AdminUser | null>(null)

  const load = useCallback(async () => {
    try {
      setUsers(await admin.users())
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not load users')
    }
  }, [])
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load()
  }, [load])

  const act = async (fn: () => Promise<void>) => {
    setError(null)
    try {
      await fn()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Action failed')
    }
    await load()
  }

  return (
    <div className="page">
      <header className="page-head">
        <h1>Faculty accounts</h1>
      </header>
      <form
        className="card inline-form"
        onSubmit={(e) => {
          e.preventDefault()
          void act(async () => {
            const u = await admin.createUser(email.trim(), name.trim())
            if (u.temp_password) setSecret({ email: u.email, password: u.temp_password })
            setEmail('')
            setName('')
          })
        }}
      >
        <h2>Add faculty</h2>
        <label className="field-label" htmlFor="nu-name">
          Name
        </label>
        <input id="nu-name" className="input" required value={name} onChange={(e) => setName(e.target.value)} />
        <label className="field-label" htmlFor="nu-email">
          Email
        </label>
        <input
          id="nu-email"
          className="input"
          type="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
        <button type="submit" className="btn btn-primary">
          Create account
        </button>
      </form>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">Email</th>
              <th scope="col">Role</th>
              <th scope="col">Status</th>
              <th scope="col">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.id}>
                <td>{u.name}</td>
                <td>{u.email}</td>
                <td>{u.role}</td>
                <td>
                  <span className={u.disabled ? 'badge badge-failed' : 'badge badge-ready'}>
                    {u.disabled ? 'disabled' : 'active'}
                  </span>
                </td>
                <td className="cell-actions">
                  {u.role !== 'admin' && (
                    <>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => void act(async () => void (await admin.updateUser(u.id, { disabled: !u.disabled })))}
                      >
                        {u.disabled ? 'Enable' : 'Disable'}
                      </button>
                      <button type="button" className="btn btn-sm" onClick={() => setResetting(u)}>
                        Reset password
                      </button>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {resetting && (
        <ConfirmDialog
          title="Reset password?"
          message={`${resetting.email} will need the new temporary password to sign in.`}
          confirmLabel="Reset"
          onClose={() => setResetting(null)}
          onConfirm={() =>
            act(async () => {
              const u = await admin.updateUser(resetting.id, { reset_password: true })
              if (u.temp_password) setSecret({ email: u.email, password: u.temp_password })
            })
          }
        />
      )}
      {secret && <TempPassword secret={secret} onClose={() => setSecret(null)} />}
    </div>
  )
}
