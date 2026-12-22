import type { Source } from '../api/types'
import { chipId, KB_META } from '../lib/sources'

const hostOf = (url: string): string => {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url
  }
}

/** Only http(s) links are clickable; anything else is shown as text. */
const safeHref = (url: string | null | undefined): string | null =>
  url && /^https?:\/\//i.test(url) ? url : null

export function SourceChips({ sources, scope }: { sources: Source[]; scope: string }) {
  if (sources.length === 0) return null
  return (
    <ol className="sources" aria-label="Sources">
      {sources.map((s, i) => {
        const meta = KB_META[s.kb] ?? { icon: '📄', label: s.kb }
        const href = s.kb === 'web' ? safeHref(s.url) : null
        const detail = s.kb === 'web' && s.url ? hostOf(s.url) : s.page ? `p.${s.page}` : null
        const body = (
          <>
            <span className="chip-num">{i + 1}</span>
            <span className="chip-icon" aria-hidden="true">
              {meta.icon}
            </span>
            <span className="chip-title">{s.title}</span>
            {detail && <span className="chip-detail">{detail}</span>}
            <span className="sr-only">({meta.label})</span>
          </>
        )
        return (
          <li key={i}>
            {href ? (
              <a
                id={chipId(scope, i + 1)}
                className={`chip chip-${s.kb}`}
                href={href}
                target="_blank"
                rel="noopener noreferrer nofollow"
                title={s.url ?? undefined}
              >
                {body}
              </a>
            ) : (
              <span
                id={chipId(scope, i + 1)}
                className={`chip chip-${s.kb}`}
                tabIndex={-1}
                title={`${meta.label}: ${s.title}${s.page ? `, page ${s.page}` : ''}`}
              >
                {body}
              </span>
            )}
          </li>
        )
      })}
    </ol>
  )
}
