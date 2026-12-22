import type { Decision } from '../api/types'
import type { ChatMessage } from '../state/useChat'
import { Markdown } from './Markdown'
import { PermissionCard } from './PermissionCard'
import { SourceChips } from './Sources'

const ROUTE_LABEL: Record<string, string> = {
  cache: 'cache',
  question: 'knowledge base',
  summarise: 'summary',
  small_talk: 'chat',
  remember: 'memory',
  web: 'web',
}

function Footer({ m }: { m: ChatMessage }) {
  const parts: string[] = []
  if (m.route) parts.push(ROUTE_LABEL[m.route] ?? m.route)
  if (m.latencyMs !== undefined) parts.push(`${(m.latencyMs / 1000).toFixed(1)} s`)
  if (m.cacheHit) parts.push('cache hit')
  if (parts.length === 0) return null
  return <div className="msg-footer">{parts.join(' · ')}</div>
}

export function MessageView({
  m,
  busy,
  onDecide,
}: {
  m: ChatMessage
  busy: boolean
  onDecide: (key: string, d: Decision) => void
}) {
  if (m.role === 'user') {
    return (
      <div className="msg msg-user">
        <div className="bubble">{m.content}</div>
      </div>
    )
  }
  const waiting = m.streaming && !m.content && !m.permission
  return (
    <article className="msg msg-assistant" aria-busy={m.streaming ? 'true' : 'false'}>
      <div className="avatar-ai" aria-hidden="true">
        ✦
      </div>
      <div className="msg-body">
        {waiting ? (
          <div className="thinking" role="status">
            <span className="dot" />
            <span className="dot" />
            <span className="dot" />
            <span className="sr-only">Thinking</span>
          </div>
        ) : (
          <div className={m.streaming ? 'prose streaming' : 'prose'}>
            <Markdown text={m.content} sourceCount={m.sources.length} scope={m.key} />
          </div>
        )}
        {m.permission && (
          <PermissionCard
            permission={m.permission}
            disabled={busy}
            onDecide={(d) => onDecide(m.key, d)}
          />
        )}
        <SourceChips sources={m.sources} scope={m.key} />
        {m.stopped && <div className="msg-note">Stopped.</div>}
        {m.error && (
          <div className="msg-error" role="alert">
            {m.error}
          </div>
        )}
        {!m.streaming && <Footer m={m} />}
      </div>
    </article>
  )
}
