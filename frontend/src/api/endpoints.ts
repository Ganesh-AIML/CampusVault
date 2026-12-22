import { api, request } from './client'
import type {
  AdminSettings,
  AdminStats,
  AdminUser,
  Decision,
  DocumentItem,
  Effort,
  MySettings,
  Preference,
  Project,
  Queued,
  StoredMessage,
  Thread,
  User,
} from './types'

const upload = (file: File): FormData => {
  const form = new FormData()
  form.append('file', file)
  return form
}

export const auth = {
  me: () => api<User>('/auth/me'),
  login: (email: string, password: string) =>
    api<User>('/auth/login', { body: { email, password } }),
  logout: () => api<void>('/auth/logout', { method: 'POST' }),
}

export const threads = {
  list: (projectId?: string) =>
    api<Thread[]>('/threads' + (projectId ? `?project_id=${encodeURIComponent(projectId)}` : '')),
  create: (body: { title?: string; project_id?: string }) =>
    api<Thread>('/threads', { body }),
  remove: (id: string) => api<void>(`/threads/${id}`, { method: 'DELETE' }),
  messages: (id: string) => api<StoredMessage[]>(`/threads/${id}/messages`),
  /** Returns the SSE response; the caller reads the stream. */
  send: (id: string, content: string, effort: Effort, signal?: AbortSignal) =>
    request(`/threads/${id}/messages`, { body: { content, effort }, signal }),
  permission: (id: string, request_id: string, decision: Decision, signal?: AbortSignal) =>
    request(`/threads/${id}/permission`, { body: { request_id, decision }, signal }),
}

export const projects = {
  list: () => api<Project[]>('/projects'),
  create: (name: string) => api<Project>('/projects', { body: { name } }),
  rename: (id: string, name: string) =>
    api<Project>(`/projects/${id}`, { method: 'PATCH', body: { name } }),
  remove: (id: string) => api<void>(`/projects/${id}`, { method: 'DELETE' }),
  documents: (id: string) => api<DocumentItem[]>(`/projects/${id}/documents`),
  upload: (id: string, file: File) =>
    api<Queued>(`/projects/${id}/documents`, { body: upload(file) }),
  removeDocument: (id: string, docId: string) =>
    api<void>(`/projects/${id}/documents/${docId}`, { method: 'DELETE' }),
}

export const documents = {
  list: () => api<DocumentItem[]>('/documents'),
  upload: (file: File) => api<Queued>('/documents', { body: upload(file) }),
  remove: (id: string) => api<void>(`/documents/${id}`, { method: 'DELETE' }),
}

export const me = {
  settings: () => api<MySettings>('/me/settings'),
  setWebMode: (web_search_mode: 'ask' | 'always') =>
    api<MySettings>('/me/settings', { method: 'PATCH', body: { web_search_mode } }),
  preferences: () => api<Preference[]>('/me/preferences'),
  removePreference: (id: string) =>
    api<void>(`/me/preferences/${encodeURIComponent(id)}`, { method: 'DELETE' }),
}

export const admin = {
  documents: () => api<DocumentItem[]>('/admin/documents'),
  upload: (file: File) => api<Queued>('/admin/documents', { body: upload(file) }),
  removeDocument: (id: string) => api<void>(`/admin/documents/${id}`, { method: 'DELETE' }),
  users: () => api<AdminUser[]>('/admin/users'),
  createUser: (email: string, name: string) =>
    api<AdminUser>('/admin/users', { body: { email, name } }),
  updateUser: (id: string, body: { disabled?: boolean; reset_password?: boolean }) =>
    api<AdminUser>(`/admin/users/${id}`, { method: 'PATCH', body }),
  stats: () => api<AdminStats>('/admin/stats'),
  settings: () => api<AdminSettings>('/admin/settings'),
  setWebSearch: (web_search_enabled: boolean) =>
    api<AdminSettings>('/admin/settings', { method: 'PATCH', body: { web_search_enabled } }),
}
