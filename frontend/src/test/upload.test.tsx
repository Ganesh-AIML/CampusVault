import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { json, mockApi } from './mockApi'
import { renderApp } from './renderApp'

afterEach(() => vi.unstubAllGlobals())

const project = { id: 'p1', name: 'NAAC Criterion 3', created_at: '', updated_at: '' }

describe('+ drawer upload', () => {
  it('uploads into the current project and shows the queued status', async () => {
    const fetchMock = mockApi({
      'GET /api/projects': () => json([project]),
      'POST /api/projects/p1/documents': () => json({ id: 'd9', status: 'queued' }, 202),
    })
    renderApp('/c?project=p1')
    expect(await screen.findByText('NAAC Criterion 3', { selector: '.chat-context' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Add files and options' }))
    expect(screen.getByText('PDF or DOCX, into this project')).toBeInTheDocument()

    const file = new File(['%PDF-1.4'], 'syllabus.pdf', { type: 'application/pdf' })
    await userEvent.upload(screen.getByTestId('file-input'), file)

    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([u, i]) => u === '/api/projects/p1/documents' && i?.method === 'POST')).toBe(true),
    )
    const [, init] = fetchMock.mock.calls.find(([u]) => u === '/api/projects/p1/documents')!
    expect((init?.body as FormData).get('file')).toBeInstanceOf(File)
    const upload = await screen.findByRole('list', { name: 'Uploads' })
    expect(upload).toHaveTextContent('syllabus.pdf')
    expect(upload).toHaveTextContent('queued')
  })
})
