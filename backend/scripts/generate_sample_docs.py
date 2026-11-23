"""Render the synthetic sample corpus (corpus/**/*.md) into PDF, DOCX and scanned PDFs.

Usage, from backend/:
    uv run python -m scripts.generate_sample_docs           # validate + render everything
    uv run python -m scripts.generate_sample_docs --check   # validate only (no rendering)

Output (gitignored, reproducible): data/sample_corpus/{global,private/<owner>}/<id>.<ext>
plus data/sample_corpus/manifest.json with each document's sections and the page each
section starts on. The golden question set cites documents by id and sections by number;
pages come from this manifest.

Every page carries the notice "Sample: not an official TCET document."
"""

from __future__ import annotations

import argparse
import hashlib
import html
import io
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
CORPUS_DIR = REPO_ROOT / "corpus"
OUT_DIR = REPO_ROOT / "data" / "sample_corpus"

SAMPLE_NOTICE = "Sample: not an official TCET document."
HEADER_TEXT = "Thakur College of Engineering and Technology (TCET), Mumbai"
SKIP_FILES = {"README.md", "facts.md"}
FORMATS = {"pdf": ".pdf", "docx": ".docx", "scanned_pdf": ".pdf"}
REQUIRED_KEYS = ("id", "title", "scope", "format", "doc_type", "issued_by", "issued_on")
FIXED_DATE = datetime(2026, 11, 21)  # fixed metadata dates keep outputs stable across runs

# Unique phrases planted for the isolation test (SECURITY.md). Each must appear only in
# its owner's document, so a leak can be detected by searching another user's results.
SECRET_PHRASES = {
    "MANGO-LANTERN-4821": "mehta-exam-cell-minutes",
    "KESTREL-9047": "shah-research-proposal-draft",
    "ORCHID-3316": "iyer-lab-budget-request",
}

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
H2_RE = re.compile(r"^(\d+)\.\s+(.+)$")
H3_RE = re.compile(r"^(\d+)\.(\d+)\s+(.+)$")


# ---------------------------------------------------------------- parsing
@dataclass
class Block:
    kind: str  # h1 | h2 | h3 | p | ul | ol | table
    text: str = ""
    items: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)


@dataclass
class SourceDoc:
    path: Path
    meta: dict[str, str]
    blocks: list[Block]

    @property
    def id(self) -> str:
        return self.meta.get("id", "")

    def out_path(self) -> Path:
        sub = (
            Path("global")
            if self.meta["scope"] == "global"
            else Path("private", self.meta["owner"])
        )
        return OUT_DIR / sub / f"{self.id}{FORMATS[self.meta['format']]}"

    def sections(self) -> list[tuple[str, str]]:
        """(number, heading) for every ## and ### heading, e.g. ("4.2", "Condonation")."""
        out = []
        for b in self.blocks:
            if b.kind == "h2" and (m := H2_RE.match(b.text)):
                out.append((m.group(1), m.group(2)))
            elif b.kind == "h3" and (m := H3_RE.match(b.text)):
                out.append((f"{m.group(1)}.{m.group(2)}", m.group(3)))
        return out


def split_front_matter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---"):
        return {}, text
    _, fm, body = text.split("---", 2)
    meta = {}
    for line in fm.strip().splitlines():
        line = line.split(" #", 1)[0].strip()  # drop trailing comments
        if line and ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip().strip("'\"")
    return meta, body


def parse_blocks(body: str) -> list[Block]:
    blocks: list[Block] = []
    para: list[str] = []

    def flush_para() -> None:
        if para:
            blocks.append(Block("p", " ".join(para)))
            para.clear()

    for raw in body.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            flush_para()
            continue
        if m := re.match(r"^(#{1,6})\s+(.+)$", stripped):
            flush_para()
            level = len(m.group(1))
            blocks.append(Block(f"h{level}", m.group(2).strip()))
        elif stripped.startswith("|"):
            flush_para()
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
                continue  # header separator row
            if not blocks or blocks[-1].kind != "table":
                blocks.append(Block("table"))
            blocks[-1].rows.append(cells)
        elif m := re.match(r"^[-*]\s+(.+)$", stripped):
            flush_para()
            if not blocks or blocks[-1].kind != "ul":
                blocks.append(Block("ul"))
            blocks[-1].items.append(m.group(1))
        elif m := re.match(r"^\d+[.)]\s+(.+)$", stripped):
            flush_para()
            if not blocks or blocks[-1].kind != "ol":
                blocks.append(Block("ol"))
            blocks[-1].items.append(m.group(1))
        elif (
            line.startswith((" ", "\t")) and blocks and blocks[-1].kind in ("ul", "ol") and not para
        ):
            blocks[-1].items[-1] += " " + stripped  # wrapped list item
        else:
            para.append(stripped)
    flush_para()
    return blocks


def load_corpus(corpus_dir: Path = CORPUS_DIR) -> list[SourceDoc]:
    docs = []
    for path in sorted(corpus_dir.rglob("*.md")):
        if path.name in SKIP_FILES:
            continue
        meta, body = split_front_matter(path.read_text(encoding="utf-8"))
        docs.append(SourceDoc(path, meta, parse_blocks(body)))
    return docs


# ---------------------------------------------------------------- validation
def validate(docs: list[SourceDoc], corpus_dir: Path = CORPUS_DIR) -> list[str]:
    errors: list[str] = []
    seen_ids: dict[str, Path] = {}
    for d in docs:
        rel = d.path.relative_to(corpus_dir).as_posix()
        err = errors.append
        for key in REQUIRED_KEYS:
            if not d.meta.get(key):
                err(f"{rel}: missing front matter '{key}'")
        if d.id != d.path.stem:
            err(f"{rel}: id '{d.id}' must equal the file name")
        if d.id in seen_ids:
            err(f"{rel}: duplicate id (also {seen_ids[d.id]})")
        seen_ids[d.id] = d.path
        if d.meta.get("format") not in FORMATS:
            err(f"{rel}: format must be one of {sorted(FORMATS)}")
        parts = d.path.relative_to(corpus_dir).parts
        scope = d.meta.get("scope")
        if scope == "global" and parts[0] != "global":
            err(f"{rel}: scope global but not under corpus/global/")
        in_owner_dir = len(parts) == 3 and parts[:2] == ("private", d.meta.get("owner"))
        if scope == "private" and not in_owner_dir:
            err(f"{rel}: private docs live in corpus/private/<owner>/ with matching owner")
        if scope not in ("global", "private"):
            err(f"{rel}: scope must be global or private")

        h1 = [b for b in d.blocks if b.kind == "h1"]
        if len(h1) != 1:
            err(f"{rel}: needs exactly one '# Title' heading, found {len(h1)}")
        numbers: set[str] = set()
        current_h2 = None
        for b in d.blocks:
            if b.kind in ("h4", "h5", "h6"):
                err(f"{rel}: heading deeper than ### is not allowed: {b.text!r}")
            elif b.kind == "h2":
                m = H2_RE.match(b.text)
                if not m:
                    err(f"{rel}: '## {b.text}' must look like '## N. Heading'")
                    continue
                current_h2 = m.group(1)
                if current_h2 in numbers:
                    err(f"{rel}: duplicate section number {current_h2}")
                numbers.add(current_h2)
            elif b.kind == "h3":
                m = H3_RE.match(b.text)
                if not m:
                    err(f"{rel}: '### {b.text}' must look like '### N.M Heading'")
                    continue
                num = f"{m.group(1)}.{m.group(2)}"
                if m.group(1) != current_h2:
                    err(f"{rel}: subsection {num} is not under section {current_h2}")
                if num in numbers:
                    err(f"{rel}: duplicate section number {num}")
                numbers.add(num)

        text = d.path.read_text(encoding="utf-8")
        if "—" in text or "–" in text:
            err(f"{rel}: contains an em or en dash")
        for email in EMAIL_RE.findall(text):
            if not email.endswith("@tcet.example"):
                err(f"{rel}: email {email} must use @tcet.example")
        bad = sorted({ch for ch in text if not _cp1252_ok(ch)})
        if bad:
            err(f"{rel}: characters the PDF fonts cannot render: {''.join(bad)!r}")
        if SAMPLE_NOTICE in text:
            err(f"{rel}: do not write the sample notice; the generator adds it")

        for phrase, owner_doc in SECRET_PHRASES.items():
            if phrase in text and d.id != owner_doc:
                err(f"{rel}: secret phrase {phrase} belongs only in {owner_doc}")
    present = {d.id for d in docs}
    for phrase, owner_doc in SECRET_PHRASES.items():
        doc = next((d for d in docs if d.id == owner_doc), None)
        if owner_doc in present and phrase not in doc.path.read_text(encoding="utf-8"):
            errors.append(f"{owner_doc}: missing its secret phrase {phrase}")
    return errors


def _cp1252_ok(ch: str) -> bool:
    try:
        ch.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


# ---------------------------------------------------------------- inline formatting
INLINE_RE = re.compile(r"(\*\*[^*]+\*\*|\*[^*\s][^*]*\*)")


def inline_runs(text: str) -> list[tuple[str, bool, bool]]:
    """Split '**bold** and *italic*' into (text, bold, italic) runs."""
    runs = []
    for part in INLINE_RE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            runs.append((part[2:-2], True, False))
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            runs.append((part[1:-1], False, True))
        else:
            runs.append((part, False, False))
    return runs


def inline_html(text: str) -> str:
    out = []
    for t, bold, italic in inline_runs(text):
        t = html.escape(t)
        out.append(f"<b>{t}</b>" if bold else f"<i>{t}</i>" if italic else t)
    return "".join(out)


def meta_line(doc: SourceDoc) -> str:
    return f"Issued by: {doc.meta.get('issued_by', '')} | Date: {doc.meta.get('issued_on', '')}"


# ---------------------------------------------------------------- PDF
PDF_CSS = """
body { font-family: sans-serif; font-size: 10.5pt; line-height: 1.35; }
h1 { font-size: 16pt; text-align: center; margin-bottom: 2pt; }
p.meta { text-align: center; font-size: 9pt; color: #444444; margin-bottom: 10pt; }
h2 { font-size: 12.5pt; margin-top: 10pt; margin-bottom: 4pt; }
h3 { font-size: 11pt; margin-top: 6pt; margin-bottom: 3pt; }
p { margin-top: 2pt; margin-bottom: 4pt; text-align: justify; }
li { margin-bottom: 2pt; }
table { border-collapse: collapse; width: 100%; margin-top: 4pt; margin-bottom: 6pt; }
th, td { border: 0.5pt solid #555555; padding: 2pt 4pt; font-size: 9pt; text-align: left; }
th { background-color: #e6e6e6; }
"""


def to_html(doc: SourceDoc) -> str:
    parts = []
    for b in doc.blocks:
        if b.kind == "h1":
            parts.append(f"<h1>{inline_html(b.text)}</h1>")
            parts.append(f'<p class="meta">{html.escape(meta_line(doc))}</p>')
        elif b.kind in ("h2", "h3"):
            parts.append(f"<{b.kind}>{inline_html(b.text)}</{b.kind}>")
        elif b.kind == "p":
            parts.append(f"<p>{inline_html(b.text)}</p>")
        elif b.kind in ("ul", "ol"):
            items = "".join(f"<li>{inline_html(i)}</li>" for i in b.items)
            parts.append(f"<{b.kind}>{items}</{b.kind}>")
        elif b.kind == "table":
            head, *rest = b.rows
            rows = ["<tr>" + "".join(f"<th>{inline_html(c)}</th>" for c in head) + "</tr>"]
            rows += [
                "<tr>" + "".join(f"<td>{inline_html(c)}</td>" for c in r) + "</tr>" for r in rest
            ]
            parts.append("<table>" + "".join(rows) + "</table>")
    return "<html><body>" + "\n".join(parts) + "</body></html>"


def render_pdf(doc: SourceDoc, out: Path) -> dict[str, int]:
    """Lay out the HTML with PyMuPDF's Story; return {heading text: 1-based page}."""
    import pymupdf

    heading_pages: dict[str, int] = {}
    story = pymupdf.Story(html=to_html(doc), user_css=PDF_CSS)
    mediabox = pymupdf.paper_rect("a4")
    where = mediabox + (56, 64, -56, -64)
    buf = io.BytesIO()
    writer = pymupdf.DocumentWriter(buf)
    page_no, more = 0, True

    def record(pos: Any) -> None:
        if pos.heading and pos.open_close & 1 and pos.text:
            heading_pages.setdefault(" ".join(pos.text.split()), page_no)

    while more:
        page_no += 1
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.element_positions(record)
        story.draw(dev)
        writer.end_page()
    writer.close()

    pdf = pymupdf.open("pdf", buf.getvalue())
    total = pdf.page_count
    for i, page in enumerate(pdf, start=1):
        grey = (0.35, 0.35, 0.35)
        page.insert_text((56, 40), HEADER_TEXT, fontsize=8, fontname="helv", color=grey)
        footer = f"{SAMPLE_NOTICE}   Page {i} of {total}"
        page.insert_text(
            (56, mediabox.height - 32), footer, fontsize=8, fontname="helv", color=grey
        )
    stamp = "D:" + FIXED_DATE.strftime("%Y%m%d%H%M%S")
    pdf.set_metadata(
        {
            "title": doc.meta["title"],
            "author": "TCET (sample)",
            "subject": SAMPLE_NOTICE,
            "creator": "generate_sample_docs.py",
            "producer": "PyMuPDF",
            "creationDate": stamp,
            "modDate": stamp,
        }
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    pdf.save(out, garbage=3, deflate=True, no_new_id=True)
    pdf.close()
    return heading_pages


def scan_pdf(src: Path, out: Path, seed: str, dpi: int = 150) -> None:
    """Turn a text PDF into an image-only PDF that looks scanned (grey, skewed, noisy)."""
    import numpy as np
    import pymupdf
    from PIL import Image

    rng = np.random.default_rng(int(hashlib.sha256(seed.encode()).hexdigest()[:8], 16))
    text_pdf = pymupdf.open(src)
    scanned = pymupdf.open()
    for page in text_pdf:
        pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
        img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
        img = img.rotate(float(rng.uniform(-0.8, 0.8)), resample=Image.BICUBIC, fillcolor=255)
        arr = np.asarray(img, dtype=np.float32)
        arr = arr * 0.92 + 12 + rng.normal(0, 9, arr.shape)  # dull paper + sensor noise
        img = Image.fromarray(arr.clip(0, 255).astype(np.uint8), "L")
        jpg = io.BytesIO()
        img.save(jpg, format="JPEG", quality=70)
        new = scanned.new_page(width=page.rect.width, height=page.rect.height)
        new.insert_image(new.rect, stream=jpg.getvalue())
    scanned.set_metadata({"title": text_pdf.metadata.get("title", ""), "subject": SAMPLE_NOTICE})
    scanned.save(out, garbage=3, deflate=True, no_new_id=True)
    text_pdf.close()
    scanned.close()


# ---------------------------------------------------------------- DOCX
def add_runs(paragraph: Any, text: str) -> None:
    for t, bold, italic in inline_runs(text):
        run = paragraph.add_run(t)
        run.bold, run.italic = bold, italic


def render_docx(doc: SourceDoc, out: Path) -> None:
    from docx import Document
    from docx.shared import Pt

    d = Document()
    section = d.sections[0]
    section.header.paragraphs[0].text = HEADER_TEXT
    section.footer.paragraphs[0].text = SAMPLE_NOTICE
    for b in doc.blocks:
        if b.kind == "h1":
            d.add_heading(b.text, level=0)
            meta = d.add_paragraph()
            meta.add_run(meta_line(doc)).italic = True
        elif b.kind == "h2":
            d.add_heading(b.text, level=1)
        elif b.kind == "h3":
            d.add_heading(b.text, level=2)
        elif b.kind == "p":
            add_runs(d.add_paragraph(), b.text)
        elif b.kind == "ul":
            for item in b.items:
                add_runs(d.add_paragraph(style="List Bullet"), item)
        elif b.kind == "ol":
            # Numbers written as text: Word's "List Number" keeps counting across lists.
            for n, item in enumerate(b.items, start=1):
                add_runs(d.add_paragraph(style="List Paragraph"), f"{n}. {item}")
        elif b.kind == "table":
            cols = max(len(r) for r in b.rows)
            table = d.add_table(rows=len(b.rows), cols=cols, style="Table Grid")
            for r, row in enumerate(b.rows):
                for c, cell in enumerate(row):
                    para = table.cell(r, c).paragraphs[0]
                    add_runs(para, cell)
                    for run in para.runs:
                        run.font.size = Pt(9)
                        run.bold = run.bold or r == 0
    props = d.core_properties
    props.title, props.author, props.subject = doc.meta["title"], "TCET (sample)", SAMPLE_NOTICE
    props.created = props.modified = FIXED_DATE
    out.parent.mkdir(parents=True, exist_ok=True)
    d.save(out)


# ---------------------------------------------------------------- main
def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def render(doc: SourceDoc) -> dict[str, Any]:
    out = doc.out_path()
    fmt = doc.meta["format"]
    sections = []
    pages = None
    if fmt in ("pdf", "scanned_pdf"):
        heading_pages = render_pdf(doc, out)
        for number, heading in doc.sections():
            # Rendered heading text: "4. Attendance" for ##, "4.2 Condonation" for ###
            label = f"{number}. {heading}" if "." not in number else f"{number} {heading}"
            key = " ".join(label.replace("*", "").split())
            sections.append({"number": number, "heading": heading, "page": heading_pages.get(key)})
        import pymupdf

        with pymupdf.open(out) as pdf:
            pages = pdf.page_count
        if fmt == "scanned_pdf":
            tmp = out.with_suffix(".text.pdf")
            out.replace(tmp)
            scan_pdf(tmp, out, seed=doc.id)
            tmp.unlink()
    else:
        render_docx(doc, out)
        sections = [{"number": n, "heading": h, "page": None} for n, h in doc.sections()]
    return {
        "id": doc.id,
        "title": doc.meta["title"],
        "scope": doc.meta["scope"],
        "owner": doc.meta.get("owner"),
        "format": fmt,
        "doc_type": doc.meta["doc_type"],
        "path": out.relative_to(OUT_DIR).as_posix(),
        "sha256": sha256(out),
        "pages": pages,
        "sections": sections,
    }


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--check", action="store_true", help="validate sources only")
    args = p.parse_args()

    docs = load_corpus()
    errors = validate(docs)
    if errors:
        print(f"{len(errors)} problem(s) in corpus/:", *errors, sep="\n  ")
        return 1
    n_global = sum(d.meta["scope"] == "global" for d in docs)
    print(f"corpus OK: {len(docs)} documents ({n_global} global, {len(docs) - n_global} private)")
    if args.check:
        return 0

    manifest = []
    for d in docs:
        entry = render(d)
        missing = [s["number"] for s in entry["sections"] if entry["pages"] and s["page"] is None]
        note = f"  (no page found for sections {missing})" if missing else ""
        print(f"  {entry['path']:<55} {entry['pages'] or '-':>3} pages{note}")
        manifest.append(entry)
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"manifest: {OUT_DIR / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
