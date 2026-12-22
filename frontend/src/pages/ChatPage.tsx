import { useCallback, useEffect, useRef } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Composer } from '../components/Composer'
import { MessageView } from '../components/MessageView'
import { readEffort } from '../lib/effort'
import { useAppData } from '../state/appData'
import { useAuth } from '../state/auth'
import { useChat } from '../state/useChat'

const SUGGESTIONS = [
  'What is the minimum attendance to sit for exams?',
  'Summarise the exam circular',
  'When does the exam form submission close?',
  'What are the rules for condonation of attendance?',
]

export function ChatPage() {
  const { threadId } = useParams()
  const [search] = useSearchParams()
  const navigate = useNavigate()
  const { user } = useAuth()
  const { threads, projects, refreshThreads } = useAppData()
  const thread = threads.find((t) => t.id === threadId)
  const projectId = (threadId ? thread?.project_id : search.get('project')) ?? undefined
  const project = projects.find((p) => p.id === projectId)

  const onThreadCreated = useCallback(
    (id: string) => {
      navigate(`/c/${id}`, { replace: true })
      void refreshThreads()
    },
    [navigate, refreshThreads],
  )
  const { messages, busy, loadError, send, stop, answerPermission } = useChat({
    threadId,
    projectId,
    onThreadCreated,
    onTurnSettled: refreshThreads,
  })

  const endRef = useRef<HTMLDivElement>(null)
  const last = messages[messages.length - 1]
  useEffect(() => {
    endRef.current?.scrollIntoView({ block: 'end' })
  }, [messages.length, last?.content.length])

  const firstName = user?.name.split(/\s+/).find((p) => !/^(prof|dr|mr|ms|mrs)\.?$/i.test(p)) ?? ''

  return (
    <div className="chat">
      {project && (
        <div className="chat-context">
          <span aria-hidden="true">📁</span> {project.name}
        </div>
      )}
      <div className="chat-scroll" aria-live="polite" aria-relevant="additions">
        {loadError && (
          <p className="form-error" role="alert">
            {loadError}
          </p>
        )}
        {messages.length === 0 && !threadId ? (
          <div className="empty-state">
            <h1 className="greeting">
              <span className="gradient-text">Hello{firstName ? `, ${firstName}` : ''}</span>
              <br />
              What can I help you find?
            </h1>
            <div className="suggestions">
              {SUGGESTIONS.map((s) => (
                <button key={s} type="button" className="suggestion" onClick={() => void send(s, readEffort())}>
                  {s}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="messages">
            {messages.map((m) => (
              <MessageView key={m.key} m={m} busy={busy} onDecide={(k, d) => void answerPermission(k, d)} />
            ))}
            <div ref={endRef} />
          </div>
        )}
      </div>
      <Composer
        busy={busy}
        projectId={projectId}
        onSend={(t, e) => void send(t, e)}
        onStop={stop}
        placeholder={project ? `Ask about ${project.name}` : undefined}
      />
    </div>
  )
}
