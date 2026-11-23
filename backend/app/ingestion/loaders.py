"""Turn a stored file into an ordered list of text blocks, each marked as heading or body.

- PDF with a text layer: PyMuPDF text with font sizes; a line set clearly larger than the body
  text is a heading, and its level comes from the size rank (largest = 1).
- PDF page without text (a scan): Tesseract OCR through PyMuPDF; headings are recognised only
  by numbering ("4. Attendance", "4.2 Condonation"), because OCR font sizes are unreliable.
- DOCX: paragraph styles ("Title", "Heading 1".."Heading 9"); table rows become "a | b | c".

Running headers and footers (the same line on most pages, page numbers ignored) are removed.
Typographic ligatures are expanded so "Office" is searchable as typed.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from app.services.storage import DOCX, PDF

MIN_TEXT_CHARS = 20  # a page with less text than this is treated as a scan and OCRed
HEADING_SIZE_GAP = 0.4  # points above the body size
MAX_HEADING_CHARS = 160
NUMBERED_HEADING = re.compile(
    r"^(?P<num>\d{1,2}\.(?:\d{1,2}(?:\.\d{1,2})*)?|\d{1,2}(?:\.\d{1,2})+)\s+(?P<title>[A-Z(].{0,90})$"
)


@dataclass
class Block:
    text: str
    page: int | None
    level: int | None = None  # heading level (1 = top), None for body text

    @property
    def is_heading(self) -> bool:
        return self.level is not None


@dataclass
class LoadedDoc:
    blocks: list[Block] = field(default_factory=list)
    pages: int | None = None
    ocr_pages: int = 0


def clean(text: str) -> str:
    return " ".join(text.replace("­", "").split())


def numbered_heading_level(text: str) -> int | None:
    """'4. Attendance' -> 2, '4.2 Condonation' -> 3 (level 1 is the document title)."""
    if text.endswith((".", ":", ";", ",")) or len(text) > MAX_HEADING_CHARS:
        return None
    m = NUMBERED_HEADING.match(text)
    if not m:
        return None
    return m.group("num").rstrip(".").count(".") + 2


# ---- PDF ------------------------------------------------------------------------------------


@dataclass
class _RawBlock:
    page: int
    size: float
    lines: list[str]

    @property
    def text(self) -> str:
        return " ".join(self.lines)


def _text_blocks(page_dict: dict, page: int, skip: set[str]) -> list[_RawBlock]:
    """Consecutive lines of one PyMuPDF block with the same font size form one block."""
    out: list[_RawBlock] = []
    for block in page_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        current: _RawBlock | None = None
        for line in block.get("lines", []):
            spans = [s for s in line.get("spans", []) if s.get("text", "").strip()]
            if not spans:
                continue
            text = clean("".join(s["text"] for s in spans))
            if _norm_running(text) in skip:
                continue
            size = round(max(s["size"] for s in spans), 1)
            if current is not None and current.size == size:
                current.lines.append(text)
            else:
                current = _RawBlock(page, size, [text])
                out.append(current)
    return out


def _body_size(blocks: list[_RawBlock]) -> float:
    """Most common size in running text. Paragraph lines span the text column (long lines);
    table cells wrap into short lines, so blocks averaging under 50 characters a line are
    ignored when estimating the body size."""
    sizes: Counter[float] = Counter()
    for b in blocks:
        if len(b.text) / len(b.lines) >= 50:
            sizes[b.size] += len(b.text)
    if not sizes:
        for b in blocks:
            sizes[b.size] += len(b.text)
    return sizes.most_common(1)[0][0] if sizes else 0.0


def _ocr_blocks(text: str, page: int) -> list[Block]:
    out: list[Block] = []
    for raw in text.splitlines():
        line = clean(raw)
        if not line:
            continue
        level = numbered_heading_level(line)
        if level is None and out and not out[-1].is_heading:
            out[-1].text += " " + line  # keep body lines together until the next heading
        else:
            out.append(Block(line, page, level))
    return out


def load_pdf(path: Path, ocr_dpi: int = 300) -> LoadedDoc:
    import pymupdf

    flags = (
        pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_LIGATURES & ~pymupdf.TEXT_PRESERVE_IMAGES
    )
    text_flags = pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_PRESERVE_LIGATURES
    doc = LoadedDoc()
    page_dicts: list[tuple[int, dict | None, str]] = []  # (page, text-layer dict, OCR text)
    with pymupdf.open(stream=path.read_bytes(), filetype="pdf") as pdf:
        doc.pages = pdf.page_count
        for number, page in enumerate(pdf, start=1):
            d = page.get_text("dict", flags=flags)
            chars = sum(
                len(s["text"].strip())
                for b in d["blocks"]
                if b.get("type") == 0
                for line in b["lines"]
                for s in line["spans"]
            )
            if chars < MIN_TEXT_CHARS and page.get_images():
                tp = page.get_textpage_ocr(language="eng", dpi=ocr_dpi, full=True)
                page_dicts.append(
                    (number, None, page.get_text("text", flags=text_flags, textpage=tp))
                )
                doc.ocr_pages += 1
            else:
                page_dicts.append((number, d, ""))

    page_lines = [_ocr_lines(t) if d is None else _dict_lines(d) for _, d, t in page_dicts]
    repeated = _running_lines(page_lines)

    raw = [
        b for number, d, _ in page_dicts if d is not None for b in _text_blocks(d, number, repeated)
    ]
    body = _body_size(raw)

    def is_heading(b: _RawBlock) -> bool:
        return (
            b.size >= body + HEADING_SIZE_GAP
            and len(b.text) <= MAX_HEADING_CHARS
            and len(b.lines) <= 3
        )

    heading_sizes = sorted({b.size for b in raw if is_heading(b)}, reverse=True)

    for number, d, ocr_text in page_dicts:
        if d is None:
            lines = [ln for ln in ocr_text.splitlines() if _norm_running(clean(ln)) not in repeated]
            doc.blocks.extend(_ocr_blocks("\n".join(lines), number))
            continue
        for b in (b for b in raw if b.page == number):
            level = heading_sizes.index(b.size) + 1 if is_heading(b) else None
            prev = doc.blocks[-1] if doc.blocks else None
            if (
                level is not None
                and prev is not None
                and prev.level == level
                and prev.page == number
                and not b.text[:1].isdigit()
            ):
                prev.text += " " + b.text  # a long heading wrapped into a second block
                continue
            doc.blocks.append(Block(b.text, number, level))
    return doc


def _dict_lines(d: dict) -> list[str]:
    """Lines in the top or bottom 10% of the page: where running headers and footers live."""
    height = d.get("height") or 1.0
    out = []
    for b in d.get("blocks", []):
        if b.get("type") != 0:
            continue
        for line in b.get("lines", []):
            y0, y1 = line["bbox"][1], line["bbox"][3]
            if y1 < 0.1 * height or y0 > 0.9 * height:
                out.append(clean("".join(s["text"] for s in line["spans"])))
    return out


def _ocr_lines(text: str) -> list[str]:
    lines = [clean(t) for t in text.splitlines() if t.strip()]
    return lines[:2] + lines[-2:]


def _norm_running(text: str) -> str:
    return re.sub(r"\d+", "#", text.lower())


def _running_lines(pages: list[list[str]]) -> set[str]:
    """Lines (digits ignored) that appear on at least 60% of pages: headers and footers."""
    if len(pages) < 2:
        return set()
    counts = Counter(n for lines in pages for n in {_norm_running(t) for t in lines})
    return {n for n, c in counts.items() if c >= max(2, 0.6 * len(pages))}


# ---- DOCX -----------------------------------------------------------------------------------


def load_docx(path: Path) -> LoadedDoc:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    d = docx.Document(str(path))
    doc = LoadedDoc(pages=None)
    for child in d.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, d)
            text = clean(para.text)
            if not text:
                continue
            style = (para.style.name if para.style is not None else "") or ""
            level = None
            if style == "Title":
                level = 1
            elif style.startswith("Heading "):
                try:
                    level = int(style.split()[1]) + 1
                except ValueError:
                    level = None
            doc.blocks.append(Block(text, None, level))
        elif tag == "tbl":
            for row in Table(child, d).rows:
                cells = []
                for cell in row.cells:
                    t = clean(cell.text)
                    if not cells or cells[-1] != t:  # merged cells repeat their text
                        cells.append(t)
                if any(cells):
                    doc.blocks.append(Block(" | ".join(cells), None))
    return doc


def load(path: Path, mime: str, ocr_dpi: int = 300) -> LoadedDoc:
    if mime == PDF:
        return load_pdf(path, ocr_dpi)
    if mime == DOCX:
        return load_docx(path)
    raise ValueError(f"unsupported mime {mime}")
