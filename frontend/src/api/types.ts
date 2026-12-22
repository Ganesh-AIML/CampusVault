// Shapes from docs/API.md and backend/app/api/*.py. Keep in sync when the contract changes.

export type Role = 'admin' | 'faculty'

export interface User {
  id: string
  name: string
  email: string
  role: Role
}

export type DocStatus = 'queued' | 'processing' | 'ready' | 'failed'

export interface DocumentItem {
  id: string
  filename: string
  scope: string
  mime: string
  size_bytes: number
  pages: number | null
  status: DocStatus
  error: string | null
  chunk_count: number
  created_at: string
  updated_at: string
}

export interface Queued {
  id: string
  status: DocStatus
}

export interface Project {
  id: string
  name: string
  created_at: string
  updated_at: string
}

export interface Thread {
  id: string
  title: string
  project_id?: string | null
  created_at: string
  updated_at: string
}

export type Kb = 'global' | 'private' | 'project' | 'web'

export interface Source {
  kb: Kb | string
  document_id?: string | null
  title: string
  page?: number | null
  heading?: string | null
  url?: string | null
}

export type Route = 'cache' | 'question' | 'summarise' | 'small_talk' | 'remember' | 'web' | string

export interface StoredMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  sources: Source[]
  route: Route | null
  created_at: string
}

export type Effort = 'low' | 'medium' | 'high'
export type Decision = 'always' | 'once' | 'deny'

export interface MySettings {
  web_search_mode: 'ask' | 'always'
  web_search_enabled_globally: boolean
}

export interface Preference {
  id: string
  text: string
}

export interface AdminUser {
  id: string
  email: string
  name: string
  role: Role
  disabled: boolean
  created_at: string
  temp_password?: string
}

export interface AdminStats {
  users: { faculty: number; disabled: number }
  documents: {
    global: number
    private: number
    project: number
    by_status: Record<string, number>
  }
  queries: {
    last_7_days: number
    by_route: Record<string, number>
    cache_hit_rate: number
    p50_latency_ms: number | null
  }
}

export interface AdminSettings {
  web_search_enabled: boolean
}
