import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { projects as projectsApi, threads as threadsApi } from '../api/endpoints'
import type { Project, Thread } from '../api/types'

// Sidebar data for faculty: projects and threads, refreshed after anything that changes them.
interface AppData {
  projects: Project[]
  threads: Thread[]
  refreshProjects: () => Promise<void>
  refreshThreads: () => Promise<void>
}

const Ctx = createContext<AppData | null>(null)

export function AppDataProvider({ enabled, children }: { enabled: boolean; children: ReactNode }) {
  const [projects, setProjects] = useState<Project[]>([])
  const [threads, setThreads] = useState<Thread[]>([])

  const refreshProjects = useCallback(async () => {
    try {
      setProjects(await projectsApi.list())
    } catch {
      // keep the last list; the page that needs it shows its own error
    }
  }, [])
  const refreshThreads = useCallback(async () => {
    try {
      setThreads(await threadsApi.list())
    } catch {
      // as above
    }
  }, [])

  useEffect(() => {
    if (!enabled) return
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refreshProjects()
    void refreshThreads()
  }, [enabled, refreshProjects, refreshThreads])

  const value = useMemo(
    () => ({ projects, threads, refreshProjects, refreshThreads }),
    [projects, threads, refreshProjects, refreshThreads],
  )
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAppData(): AppData {
  const ctx = useContext(Ctx)
  if (!ctx) throw new Error('useAppData outside AppDataProvider')
  return ctx
}
