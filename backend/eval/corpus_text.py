"""Extract plain text from the rendered sample corpus and map character offsets to pages and
sections, so any chunking strategy can be scored against the golden set's (doc, section) labels.

Extraction is deliberately naive (what v1 did): PyMuPDF text for PDFs, python-docx for DOCX,
nothing for image-only scans (no OCR yet). Typographic ligatures are expanded.
"""

from __future__ import annotations

import bisect
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
CORPUS_OUT = REPO_ROOT / "data" / "sample_corpus"


def norm(text: str) -> str:
    return " ".join(text.split())


@dataclass
class DocText:
    id: str
    title: str
    scope: str
    owner: str | None
    format: str
    text: str = ""
    page_starts: list[int] = field(default_factory=list)  # offset of each page; [] for DOCX
    section_starts: list[int] = field(default_factory=list)
    section_numbers: list[str] = field(default_factory=list)
    sections_missing: list[str] = field(default_factory=list)  # headings not found in the text

    def pages(self) -> list[tuple[int | None, int, int]]:
        """(page number or None, start, end) spans covering the text."""
        if not self.page_starts:
            return [(None, 0, len(self.text))]
        ends = self.page_starts[1:] + [len(self.text)]
        return [(i + 1, s, e) for i, (s, e) in enumerate(zip(self.page_starts, ends, strict=True))]

    def page_at(self, offset: int) -> int | None:
        if not self.page_starts:
            return None
        return bisect.bisect_right(self.page_starts, offset)

    def sections_between(self, start: int, end: int) -> list[str]:
        """Section numbers overlapping text[start:end] (text before the first heading has none)."""
        lo = bisect.bisect_right(self.section_starts, start) - 1
        hi = bisect.bisect_right(self.section_starts, max(start, end - 1)) - 1
        return self.section_numbers[max(lo, 0) : hi + 1]


def _pdf_pages(path: Path) -> list[str]:
    import pymupdf

    flags = pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_PRESERVE_LIGATURES
    with pymupdf.open(path) as pdf:
        return [norm(page.get_text(flags=flags)) for page in pdf]


def _docx_text(path: Path) -> str:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    d = docx.Document(str(path))
    parts: list[str] = []
    for child in d.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            parts.append(Paragraph(child, d).text)
        elif tag == "tbl":
            for row in Table(child, d).rows:
                parts.append(" | ".join(cell.text for cell in row.cells))
    return norm("\n".join(parts))


def _locate_sections(doc: DocText, sections: list[dict[str, Any]]) -> None:
    """Find each heading ("4. Attendance", "4.2 Condonation") in order in the text."""
    pos = 0
    for s in sections:
        number, heading = s["number"], s["heading"]
        label = f"{number}. {heading}" if "." not in number else f"{number} {heading}"
        label = norm(label.replace("*", ""))
        at = doc.text.find(label, pos)
        if at < 0:
            doc.sections_missing.append(number)
            continue
        doc.section_starts.append(at)
        doc.section_numbers.append(number)
        pos = at + len(label)


def load_doc_texts(out_dir: Path = CORPUS_OUT) -> list[DocText]:
    manifest_path = out_dir / "manifest.json"
    if not manifest_path.exists():
        raise SystemExit(
            f"{manifest_path} not found. Render the corpus first: "
            "uv run python -m scripts.generate_sample_docs"
        )
    docs = []
    for entry in json.loads(manifest_path.read_text(encoding="utf-8")):
        d = DocText(entry["id"], entry["title"], entry["scope"], entry["owner"], entry["format"])
        path = out_dir / entry["path"]
        if entry["format"] == "docx":
            d.text = _docx_text(path)
        else:
            pages = _pdf_pages(path)
            offset = 0
            for p in pages:
                d.page_starts.append(offset)
                offset += len(p) + 1
            d.text = " ".join(pages)
        _locate_sections(d, entry["sections"])
        docs.append(d)
    return docs
