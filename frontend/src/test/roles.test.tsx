import { screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { adminUser, json, mockApi } from './mockApi'
import { renderApp } from './renderApp'

afterEach(() => vi.unstubAllGlobals())

describe('role-based routes', () => {
  it('hides admin routes and links from faculty', async () => {
    const fetchMock = mockApi({})
    renderApp('/admin/users')
    expect(await screen.findByRole('textbox', { name: 'Message' })).toBeInTheDocument()
    expect(screen.queryByText('Faculty accounts')).not.toBeInTheDocument()
    expect(screen.queryByText('Global documents')).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: /New chat/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /New project/ })).toBeInTheDocument()
    expect(fetchMock.mock.calls.some(([u]) => String(u).startsWith('/api/admin'))).toBe(false)
  })

  it('shows admin pages to the admin and keeps them out of faculty chat', async () => {
    mockApi(
      {
        'GET /api/admin/users': () =>
          json([{ id: 'f1', email: 'f@example.edu', name: 'Prof. Rao', role: 'faculty', disabled: false, created_at: '' }]),
      },
      adminUser,
    )
    renderApp('/c')
    expect(await screen.findByRole('heading', { name: 'Usage stats' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Faculty accounts/ })).toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: 'Message' })).not.toBeInTheDocument()
  })

  it('sends signed-out users to the login page', async () => {
    mockApi({}, null)
    renderApp('/c')
    await waitFor(() => expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument())
  })
})
