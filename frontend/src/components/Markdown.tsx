import ReactMarkdown from 'react-markdown'
import rehypeSanitize from 'rehype-sanitize'
import { citationIndex, linkCitations } from '../lib/citations'
import { chipId } from '../lib/sources'

// Model output is untrusted: react-markdown never renders raw HTML, and rehype-sanitize applies
// GitHub's allow-list on top. Links open in a new tab without a referrer.
export function Markdown({
  text,
  sourceCount,
  scope,
}: {
  text: string
  sourceCount: number
  scope: string
}) {
  return (
    <ReactMarkdown
      rehypePlugins={[rehypeSanitize]}
      components={{
        a({ href, children }) {
          const n = citationIndex(href)
          if (n !== null) {
            return (
              <sup className="cite">
                <a
                  href={`#${chipId(scope, n)}`}
                  aria-label={`Source ${n}`}
                  onClick={(e) => {
                    e.preventDefault()
                    const chip = document.getElementById(chipId(scope, n))
                    chip?.focus()
                    chip?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
                  }}
                >
                  {n}
                </a>
              </sup>
            )
          }
          return (
            <a href={href} target="_blank" rel="noopener noreferrer nofollow">
              {children}
            </a>
          )
        },
      }}
    >
      {linkCitations(text, sourceCount)}
    </ReactMarkdown>
  )
}
