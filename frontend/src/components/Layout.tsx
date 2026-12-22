import { useEffect, useState } from 'react'
import { Outlet } from 'react-router-dom'
import type { User } from '../api/types'
import { IconMenu } from './Icons'
import { Sidebar } from './Sidebar'

const NARROW = '(max-width: 860px)'

export function Layout({ user }: { user: User }) {
  const [collapsed, setCollapsed] = useState(false) // desktop: hide the sidebar
  const [drawerOpen, setDrawerOpen] = useState(false) // narrow screens: off-canvas drawer
  const [narrow, setNarrow] = useState(() => window.matchMedia(NARROW).matches)

  useEffect(() => {
    const mq = window.matchMedia(NARROW)
    const on = () => setNarrow(mq.matches)
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [])

  useEffect(() => {
    if (!drawerOpen) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setDrawerOpen(false)
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [drawerOpen])

  const sidebarVisible = narrow ? drawerOpen : !collapsed
  const toggle = () => (narrow ? setDrawerOpen((o) => !o) : setCollapsed((c) => !c))

  return (
    <div className={`app ${sidebarVisible ? 'with-sidebar' : 'no-sidebar'} ${narrow ? 'narrow' : ''}`}>
      <aside id="sidebar" className="sidebar" aria-label="Sidebar" hidden={!sidebarVisible}>
        <Sidebar user={user} onNavigate={() => narrow && setDrawerOpen(false)} />
      </aside>
      {narrow && drawerOpen && <div className="scrim" aria-hidden="true" onClick={() => setDrawerOpen(false)} />}
      <div className="main">
        <header className="topbar">
          <button
            type="button"
            className="icon-btn"
            aria-label={sidebarVisible ? 'Hide sidebar' : 'Show sidebar'}
            aria-controls="sidebar"
            aria-expanded={sidebarVisible}
            onClick={toggle}
          >
            <IconMenu />
          </button>
        </header>
        <main className="content">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
