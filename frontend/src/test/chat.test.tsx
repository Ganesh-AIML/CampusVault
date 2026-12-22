import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { callsTo, controlledStream, json, mockApi, sseResponse } from './mockApi'
import { renderApp } from './renderApp'

const thread = { id: 't1', title: 'New chat', project_id: null, created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-01T00:00:00Z' }

afterEach(() => vi.unstubAllGlobals())

async function ask(text: string) {
  const box = await screen.findByRole('textbox', { name: 'Message' })
  await userEvent.type(box, text)
  await userEvent.keyboard('{Enter}')
}

describe('chat', () => {
  it('creates the thread lazily, streams tokens, renders sources, citations and the footer', async () => {
    const fetchMock = mockApi({
      'POST /api/threads': () => json(thread, 201),
      'POST /api/threads/t1/messages': () =>
        sseResponse([
          ['route', { route: 'question' }],
          ['token', { text: 'Minimum attendance is ' }],
          ['token', { text: '75% [1].' }],
          ['sources', [{ kb: 'global', document_id: 'd1', title: 'Academic Rules 2026', page: 4 }, { kb: 'web', title: 'AICTE', url: 'https://www.aicte-india.org/x' }]],
          ['done', { message_id: 'm1', latency_ms: 1234, cache_hit: false }],
        ]),
    })
    renderApp('/c')
    await ask('What is the minimum attendance?')

    expect(await screen.findByText(/Minimum attendance is 75%/)).toBeInTheDocument()
    expect(screen.getByText('Academic Rules 2026')).toBeInTheDocument()
    expect(screen.getByText('p.4')).toBeInTheDocument()
    expect(screen.getByText('aicte-india.org')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Source 1' })).toBeInTheDocument()
    expect(screen.getByText('knowledge base · 1.2 s')).toBeInTheDocument()
    expect(callsTo(fetchMock, 'POST', '/api/threads')).toEqual([{}])
    expect(callsTo(fetchMock, 'POST', '/api/threads/t1/messages')[0]).toMatchObject({
      content: 'What is the minimum attendance?',
    })
  })

  it('accumulates tokens as they arrive and stop aborts the request', async () => {
    let stream: ReturnType<typeof controlledStream> | undefined
    let signal: AbortSignal | null | undefined
    mockApi({
      'POST /api/threads': () => json(thread, 201),
      'POST /api/threads/t1/messages': (init) => {
        signal = init.signal
        stream = controlledStream(init.signal)
        return stream.response
      },
    })
    renderApp('/c')
    await ask('Summarise the exam circular')
    await waitFor(() => expect(stream).toBeDefined())

    act(() => stream!.push([['token', { text: 'First ' }]]))
    expect(await screen.findByText('First')).toBeInTheDocument()
    act(() => stream!.push([['token', { text: 'second' }]]))
    expect(await screen.findByText('First second')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Stop answer' }))
    expect(signal?.aborted).toBe(true)
    expect(await screen.findByText('Stopped.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Send message' })).toBeInTheDocument()
  })

  it('sends the effort chosen with the slider in the + drawer', async () => {
    const fetchMock = mockApi({
      'POST /api/threads': () => json(thread, 201),
      'POST /api/threads/t1/messages': () => sseResponse([['done', { message_id: 'm', latency_ms: 5, cache_hit: true }]]),
    })
    renderApp('/c')
    await userEvent.click(await screen.findByRole('button', { name: 'Add files and options' }))
    expect(screen.getByRole('button', { name: /Upload files/ })).toBeInTheDocument()
    const slider = screen.getByRole('slider', { name: /Effort/ })
    expect(slider).toHaveValue('1') // Medium by default
    fireEvent.change(slider, { target: { value: '2' } })
    expect(slider).toHaveAttribute('aria-valuetext', 'High')

    await ask('hi')
    await waitFor(() => expect(callsTo(fetchMock, 'POST', '/api/threads/t1/messages')).toHaveLength(1))
    expect(callsTo(fetchMock, 'POST', '/api/threads/t1/messages')[0]).toEqual({ content: 'hi', effort: 'high' })
  })

  it('shows the permission card with the exact query and posts the decision', async () => {
    const fetchMock = mockApi({
      'POST /api/threads': () => json(thread, 201),
      'POST /api/threads/t1/messages': () =>
        sseResponse([
          ['route', { route: 'question' }],
          ['permission_request', { request_id: 'r1', query: 'AICTE internship credit guidelines 2026' }],
        ]),
      'POST /api/threads/t1/permission': () =>
        sseResponse([
          ['route', { route: 'web' }],
          ['token', { text: 'AICTE requires credits.' }],
          ['sources', [{ kb: 'web', title: 'AICTE', url: 'https://aicte-india.org/a' }]],
          ['done', { message_id: 'm2', latency_ms: 900, cache_hit: false }],
        ]),
    })
    renderApp('/c')
    await ask('Latest AICTE internship credit rules?')

    expect(await screen.findByText('"AICTE internship credit guidelines 2026"')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Always allow' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Deny' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Allow once' }))

    expect(await screen.findByText('AICTE requires credits.')).toBeInTheDocument()
    expect(callsTo(fetchMock, 'POST', '/api/threads/t1/permission')).toEqual([{ request_id: 'r1', decision: 'once' }])
    expect(screen.getByText('Web search allowed once')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Allow once' })).not.toBeInTheDocument()
  })

  it('loads history for an existing thread and shows server errors', async () => {
    mockApi({
      'GET /api/threads': () => json([thread]),
      'GET /api/threads/t1/messages': () =>
        json([
          { id: 'a', role: 'user', content: 'Old question', sources: [], route: null, created_at: '' },
          { id: 'b', role: 'assistant', content: 'Old answer', sources: [{ kb: 'private', title: 'Marks.pdf', page: 1 }], route: 'question', created_at: '' },
        ]),
      'POST /api/threads/t1/messages': () => json({ detail: { code: 'thread_busy', message: 'Wait for the current answer to finish' } }, 409),
    })
    renderApp('/c/t1')
    expect(await screen.findByText('Old answer')).toBeInTheDocument()
    expect(screen.getByText('Marks.pdf')).toBeInTheDocument()
    await ask('again')
    expect(await screen.findByText('Wait for the current answer to finish')).toBeInTheDocument()
  })
})
