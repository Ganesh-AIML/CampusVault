// Minimal Server-Sent Events parser for a fetch() body. EventSource cannot POST, and the chat
// endpoints are POSTs, so we read the stream ourselves. Follows the WHATWG event-stream rules
// that matter here: events end at a blank line, multiple data lines join with "\n", lines
// starting with ":" are comments, and CRLF / CR / LF all end a line. Chunks may split anywhere.

export interface SSEEvent {
  event: string
  data: string
}

export class SSEParser {
  private buffer = ''
  private eventName = ''
  private dataLines: string[] = []

  /** Feed decoded text; returns the events completed by this chunk. */
  feed(chunk: string): SSEEvent[] {
    this.buffer += chunk
    const out: SSEEvent[] = []
    for (;;) {
      const match = /\r\n|\r|\n/.exec(this.buffer)
      if (!match) break
      // a lone "\r" at the very end may be the first half of "\r\n": wait for more input
      if (match[0] === '\r' && match.index === this.buffer.length - 1) break
      const line = this.buffer.slice(0, match.index)
      this.buffer = this.buffer.slice(match.index + match[0].length)
      const event = this.line(line)
      if (event) out.push(event)
    }
    return out
  }

  /** Flush at end of stream: a final event without a trailing blank line is dispatched. */
  end(): SSEEvent[] {
    const out: SSEEvent[] = []
    if (this.buffer) {
      const event = this.line(this.buffer)
      this.buffer = ''
      if (event) out.push(event)
    }
    const last = this.line('')
    if (last) out.push(last)
    return out
  }

  private line(line: string): SSEEvent | null {
    if (line === '') {
      if (this.dataLines.length === 0) {
        this.eventName = ''
        return null
      }
      const event = { event: this.eventName || 'message', data: this.dataLines.join('\n') }
      this.eventName = ''
      this.dataLines = []
      return event
    }
    if (line.startsWith(':')) return null
    const colon = line.indexOf(':')
    const field = colon === -1 ? line : line.slice(0, colon)
    let value = colon === -1 ? '' : line.slice(colon + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'event') this.eventName = value
    else if (field === 'data') this.dataLines.push(value)
    return null
  }
}

/** Read an SSE response body and yield parsed events until the stream ends. */
export async function* readSSE(res: Response): AsyncGenerator<SSEEvent> {
  if (!res.body) return
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  const parser = new SSEParser()
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      yield* parser.feed(decoder.decode(value, { stream: true }))
    }
    yield* parser.feed(decoder.decode())
    yield* parser.end()
  } finally {
    reader.releaseLock()
  }
}
