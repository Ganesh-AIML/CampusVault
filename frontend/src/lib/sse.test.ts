import { describe, expect, it } from 'vitest'
import { readSSE, SSEParser } from './sse'

const feedAll = (chunks: string[]) => {
  const p = new SSEParser()
  const events = chunks.flatMap((c) => p.feed(c))
  return [...events, ...p.end()]
}

describe('SSEParser', () => {
  it('parses one event', () => {
    expect(feedAll(['event: token\ndata: {"text":"Hi"}\n\n'])).toEqual([
      { event: 'token', data: '{"text":"Hi"}' },
    ])
  })

  it('parses several events in one chunk', () => {
    const events = feedAll([
      'event: route\ndata: {"route":"question"}\n\nevent: token\ndata: {"text":"a"}\n\nevent: token\ndata: {"text":"b"}\n\n',
    ])
    expect(events.map((e) => e.event)).toEqual(['route', 'token', 'token'])
  })

  it('handles an event split across chunks at every position', () => {
    const raw = 'event: token\ndata: {"text":"héllo"}\n\nevent: done\ndata: {}\n\n'
    for (let i = 1; i < raw.length; i++) {
      const events = feedAll([raw.slice(0, i), raw.slice(i)])
      expect(events).toEqual([
        { event: 'token', data: '{"text":"héllo"}' },
        { event: 'done', data: '{}' },
      ])
    }
  })

  it('handles CRLF split between chunks, comments and multi-line data', () => {
    const events = feedAll([': keep-alive\r', '\nevent: token\r\ndata: a\r\ndata: b\r', '\n\r\n'])
    expect(events).toEqual([{ event: 'token', data: 'a\nb' }])
  })

  it('defaults the event name to message and flushes a final event without a blank line', () => {
    expect(feedAll(['data: x'])).toEqual([{ event: 'message', data: 'x' }])
  })

  it('ignores blank lines with no data', () => {
    expect(feedAll(['\n\nevent: ping\n\n'])).toEqual([])
  })
})

describe('readSSE', () => {
  it('decodes a byte stream whose chunks split a multi-byte character', async () => {
    const bytes = new TextEncoder().encode('event: token\ndata: {"text":"₹"}\n\n')
    const cut = bytes.indexOf(0xe2) + 1 // inside the 3-byte rupee sign
    const body = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(bytes.slice(0, cut))
        c.enqueue(bytes.slice(cut))
        c.close()
      },
    })
    const events = []
    for await (const e of readSSE(new Response(body))) events.push(e)
    expect(events).toEqual([{ event: 'token', data: '{"text":"₹"}' }])
  })
})
