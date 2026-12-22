import { useEffect, useState } from 'react'
import { ApiError } from '../api/client'
import { admin, me } from '../api/endpoints'
import type { MySettings, Preference } from '../api/types'
import { IconTrash } from '../components/Icons'
import { useAuth } from '../state/auth'
import { getThemePref, setThemePref } from '../state/theme'
import type { ThemePref } from '../state/theme'

function ThemeSection() {
  const [pref, setPref] = useState<ThemePref>(getThemePref)
  return (
    <section className="card" aria-labelledby="theme-h">
      <h2 id="theme-h">Appearance</h2>
      <div className="segmented" role="radiogroup" aria-label="Theme">
        {(['system', 'dark', 'light'] as const).map((t) => (
          <button
            key={t}
            type="button"
            role="radio"
            aria-checked={pref === t}
            className={pref === t ? 'seg on' : 'seg'}
            onClick={() => {
              setPref(t)
              setThemePref(t)
            }}
          >
            {t === 'system' ? 'System' : t === 'dark' ? 'Dark' : 'Light'}
          </button>
        ))}
      </div>
    </section>
  )
}

function FacultySettings() {
  const [settings, setSettings] = useState<MySettings | null>(null)
  const [prefs, setPrefs] = useState<Preference[]>([])
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    me.settings()
      .then(setSettings)
      .catch((e: unknown) => setError(e instanceof ApiError ? e.message : 'Could not load settings'))
    me.preferences()
      .then(setPrefs)
      .catch(() => setPrefs([]))
  }, [])

  return (
    <>
      <section className="card" aria-labelledby="web-h">
        <h2 id="web-h">Web search</h2>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        {settings && !settings.web_search_enabled_globally && (
          <p className="notice">The admin has turned web search off for the college. Answers come only from documents.</p>
        )}
        {settings && (
          <div className="setting-row">
            <div>
              <strong>{settings.web_search_mode === 'always' ? 'Always allowed' : 'Ask every time'}</strong>
              <p className="muted">
                {settings.web_search_mode === 'always'
                  ? 'Scrubbed queries are sent to the web without asking.'
                  : 'You see the exact query and approve it before anything is sent.'}
              </p>
            </div>
            {settings.web_search_mode === 'always' && (
              <button
                type="button"
                className="btn"
                onClick={async () => {
                  try {
                    setSettings(await me.setWebMode('ask'))
                  } catch (e) {
                    setError(e instanceof ApiError ? e.message : 'Could not update')
                  }
                }}
              >
                Revoke "Always allow"
              </button>
            )}
          </div>
        )}
      </section>
      <section className="card" aria-labelledby="pref-h">
        <h2 id="pref-h">Saved preferences</h2>
        <p className="muted">Saved when you say "remember that ...". Used to shape answers.</p>
        {prefs.length === 0 ? (
          <p className="empty">No saved preferences.</p>
        ) : (
          <ul className="pref-list">
            {prefs.map((p) => (
              <li key={p.id}>
                <span>{p.text}</span>
                <button
                  type="button"
                  className="icon-btn icon-btn-sm"
                  aria-label={`Delete preference: ${p.text}`}
                  onClick={async () => {
                    await me.removePreference(p.id).catch(() => undefined)
                    setPrefs(await me.preferences().catch(() => prefs))
                  }}
                >
                  <IconTrash />
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  )
}

function AdminWebSwitch() {
  const [enabled, setEnabled] = useState<boolean | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    admin
      .settings()
      .then((s) => setEnabled(s.web_search_enabled))
      .catch((e: unknown) => setError(e instanceof ApiError ? e.message : 'Could not load settings'))
  }, [])
  return (
    <section className="card" aria-labelledby="aw-h">
      <h2 id="aw-h">College-wide web search</h2>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {enabled !== null && (
        <label className="switch-row">
          <input
            type="checkbox"
            role="switch"
            className="switch"
            checked={enabled}
            onChange={async (e) => {
              try {
                setEnabled((await admin.setWebSearch(e.target.checked)).web_search_enabled)
              } catch (err) {
                setError(err instanceof ApiError ? err.message : 'Could not update')
              }
            }}
          />
          <span>
            <strong>Allow web search</strong>
            <span className="muted"> When off, no faculty member can trigger a web search.</span>
          </span>
        </label>
      )}
    </section>
  )
}

export function SettingsPage() {
  const { user, logout } = useAuth()
  return (
    <div className="page">
      <header className="page-head">
        <h1>Settings</h1>
      </header>
      <section className="card" aria-labelledby="acct-h">
        <h2 id="acct-h">Account</h2>
        <div className="setting-row">
          <div>
            <strong>{user?.name}</strong>
            <p className="muted">{user?.email}</p>
          </div>
          <button type="button" className="btn" onClick={() => void logout()}>
            Log out
          </button>
        </div>
      </section>
      {user?.role === 'admin' ? <AdminWebSwitch /> : <FacultySettings />}
      <ThemeSection />
    </div>
  )
}
