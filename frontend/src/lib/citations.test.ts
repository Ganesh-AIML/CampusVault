import { describe, expect, it } from 'vitest'
import { citationIndex, linkCitations } from './citations'

describe('linkCitations', () => {
  it('links markers that point at a source and leaves others', () => {
    expect(linkCitations('75% [1][2], see [9].', 2)).toBe('75% [1](#cite-1)[2](#cite-2), see [9].')
  })
  it('does not touch existing markdown links or answers without sources', () => {
    expect(linkCitations('[1](http://x)', 1)).toBe('[1](http://x)')
    expect(linkCitations('a [1]', 0)).toBe('a [1]')
  })
  it('parses the anchor back', () => {
    expect(citationIndex('#cite-3')).toBe(3)
    expect(citationIndex('https://x')).toBeNull()
  })
})
