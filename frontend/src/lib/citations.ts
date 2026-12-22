// Answers cite sources as [1], [2] ... (1-based positions in the `sources` event). We turn each
// marker that points at a real source into a markdown link to "#cite-<n>", which the message
// renderer shows as a small superscript that focuses the matching source chip.

const MARKER = /\[(\d{1,2})\](?!\()/g

export function linkCitations(text: string, sourceCount: number): string {
  if (sourceCount === 0) return text
  return text.replace(MARKER, (whole, n: string) => {
    const i = Number(n)
    return i >= 1 && i <= sourceCount ? `[${n}](#cite-${n})` : whole
  })
}

export function citationIndex(href: string | undefined): number | null {
  const m = /^#cite-(\d{1,2})$/.exec(href ?? '')
  return m ? Number(m[1]) : null
}
