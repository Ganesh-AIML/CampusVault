"""Structure-aware chunking.

Parents are sections: each heading starts one, and its text runs to the next heading. The
heading path ("Examination Rules 2026 > 7. Absence from ISE > 7.2 Procedure") keeps the context
that the section's own text often leaves out.

Children are what gets embedded and keyword-indexed: pieces of about `max_tokens` tokens cut
at paragraph, then sentence, then word boundaries, overlapping by about `overlap_tokens`, each
prefixed with the heading path. A search hit on a child can later be expanded to its parent.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from app.ingestion.loaders import Block, LoadedDoc

TokenCounter = Callable[[str], int]
SENTENCE_END = re.compile(r"(?<=[.!?;:])\s+(?=[A-Z0-9(\"'])")
PATH_SEP = " > "


@dataclass
class Section:
    position: int
    heading: str
    path: list[str]
    paragraphs: list[str] = field(default_factory=list)
    page_start: int | None = None
    page_end: int | None = None

    @property
    def text(self) -> str:
        return "\n".join(self.paragraphs)

    @property
    def path_text(self) -> str:
        return PATH_SEP.join(self.path)


@dataclass(frozen=True)
class Child:
    section_position: int
    index: int  # position within the whole document
    text: str  # heading path + body piece: what is embedded and BM25-indexed
    page: int | None


def build_sections(doc: LoadedDoc) -> list[Section]:
    """Sections with body text, in reading order. Headings with no text of their own (for
    example "4. Attendance" directly followed by "4.1 ...") only appear in their children's path.
    """
    sections: list[Section] = []
    stack: list[Block] = []
    current: Section | None = None

    def start(heading: str) -> Section:
        return Section(len(sections), heading, [b.text for b in stack])

    for block in doc.blocks:
        if block.is_heading:
            assert block.level is not None
            while stack and (stack[-1].level or 0) >= block.level:
                stack.pop()
            stack.append(block)
            current = None
            continue
        if current is None:
            current = start(stack[-1].text if stack else "")
            sections.append(current)
        current.paragraphs.append(block.text)
        if block.page is not None:
            current.page_start = current.page_start or block.page
            current.page_end = block.page
    return sections


def _units(paragraph: str, count: TokenCounter, max_tokens: int) -> list[str]:
    """Split one paragraph into pieces that each fit in max_tokens."""
    if count(paragraph) <= max_tokens:
        return [paragraph]
    out: list[str] = []
    for sentence in SENTENCE_END.split(paragraph):
        if count(sentence) <= max_tokens:
            out.append(sentence)
            continue
        words, piece = sentence.split(), []
        for w in words:
            if piece and count(" ".join([*piece, w])) > max_tokens:
                out.append(" ".join(piece))
                piece = []
            piece.append(w)
        if piece:
            out.append(" ".join(piece))
    return out


def split_children(
    sections: list[Section],
    count: TokenCounter,
    max_tokens: int = 300,
    overlap_tokens: int = 50,
) -> list[Child]:
    children: list[Child] = []
    for section in sections:
        units = [u for p in section.paragraphs for u in _units(p, count, max_tokens)]
        sizes = [count(u) for u in units]
        start = 0
        while start < len(units):
            end, total = start, 0
            while end < len(units) and (end == start or total + sizes[end] <= max_tokens):
                total += sizes[end]
                end += 1
            body = "\n".join(units[start:end])
            header = section.path_text
            children.append(
                Child(
                    section_position=section.position,
                    index=len(children),
                    text=f"{header}\n{body}" if header else body,
                    page=section.page_start,
                )
            )
            if end >= len(units):
                break
            # step back over trailing units worth up to overlap_tokens, but always advance
            back, carried = end, 0
            while back - 1 > start and carried + sizes[back - 1] <= overlap_tokens:
                back -= 1
                carried += sizes[back]
            start = back
    return children
