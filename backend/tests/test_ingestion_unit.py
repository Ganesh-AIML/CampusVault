"""Ingestion without services: loaders (PDF, DOCX, OCR), sections, children, BM25 files."""

import shutil

import pytest
from conftest import render_sample, word_count

from app.core.config import Settings
from app.ingestion.chunking import build_sections, split_children
from app.ingestion.loaders import Block, LoadedDoc, _running_lines, load, numbered_heading_level
from app.ingestion.pipeline import IngestError, parse_document
from app.retrieval.stores import bm25_store
from app.services.storage import DOCX, PDF


def has_tesseract() -> bool:
    return shutil.which("tesseract") is not None or shutil.os.path.exists(
        r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    )


@pytest.mark.parametrize(
    ("text", "level"),
    [
        ("4. Attendance", 2),
        ("4.2 Condonation", 3),
        ("1.2.3 Deep heading", 4),
        ("1. Apply on TCET-ERP.", None),  # a sentence in a numbered list
        ("3 Purchase Committee meeting", None),  # table row: no dot after the number
        ("Attendance", None),
    ],
)
def test_numbered_heading_level(text, level):
    assert numbered_heading_level(text) == level


@pytest.mark.parametrize("fmt", ["pdf", "docx", "scanned_pdf"])
def test_loader_finds_structure(tmp_path, monkeypatch, fmt):
    if fmt == "scanned_pdf" and not has_tesseract():
        pytest.skip("Tesseract not installed")
    path = render_sample(tmp_path, monkeypatch, fmt)
    loaded = load(path, DOCX if fmt == "docx" else PDF)
    headings = [b.text for b in loaded.blocks if b.is_heading]
    for h in ("1. Attendance", "1.1 Minimum attendance", "1.2 Condonation", "2. ATKT"):
        assert h in headings, headings
    text = " ".join(b.text for b in loaded.blocks)
    assert "75%" in text and "Year drop" in text
    assert loaded.ocr_pages == (1 if fmt == "scanned_pdf" else 0)

    sections = build_sections(loaded)
    by_heading = {s.heading: s for s in sections}
    cond = by_heading["1.2 Condonation"]
    assert cond.path[-2:] == ["1. Attendance", "1.2 Condonation"]
    assert "10%" in cond.text
    assert "1. Attendance" not in by_heading  # no text of its own: only in children's paths


def test_running_headers_and_footers_detected():
    pages = [
        ["TCET, Mumbai", body, f"Sample notice. Page {i} of 3"]
        for i, body in enumerate(["Attendance rules", "ATKT rules", "Fee rules"], start=1)
    ]
    assert _running_lines(pages) == {"tcet, mumbai", "sample notice. page # of #"}
    assert _running_lines(pages[:1]) == set()  # one page: nothing to compare


def test_children_carry_path_and_overlap():
    doc = LoadedDoc(
        blocks=[
            Block("Leave Policy", 1, 1),
            Block("2. Casual Leave", 1, 2),
            *[Block(f"Sentence number {i} about casual leave rules.", 1) for i in range(40)],
        ]
    )
    sections = build_sections(doc)
    children = split_children(sections, word_count, max_tokens=40, overlap_tokens=10)
    assert len(children) > 3
    for c in children:
        header, body = c.text.split("\n", 1)
        assert header == "Leave Policy > 2. Casual Leave"
        assert word_count(body) <= 40
    first, second = children[0].text.splitlines()[1:], children[1].text.splitlines()[1:]
    assert first[-1] == second[0]  # overlap: the last sentence is repeated
    assert [c.index for c in children] == list(range(len(children)))


def test_long_paragraph_is_split_by_words():
    doc = LoadedDoc(blocks=[Block("word " * 500, 1)])
    children = split_children(build_sections(doc), word_count, max_tokens=100, overlap_tokens=0)
    assert len(children) == 5 and all(word_count(c.text) <= 100 for c in children)


def test_parse_document_errors(tmp_path):
    settings = Settings(_env_file=None, app_env="test")
    with pytest.raises(IngestError) as e:
        parse_document(tmp_path / "missing.pdf", PDF, word_count, settings)
    assert e.value.code == "file_missing"
    import pymupdf

    blank = tmp_path / "blank.pdf"
    d = pymupdf.open()
    d.new_page()
    d.save(blank)
    with pytest.raises(IngestError) as e:
        parse_document(blank, PDF, word_count, settings)
    assert e.value.code == "no_text"


def test_bm25_rebuild_search_and_remove(tmp_path):
    ids = ["d1:0", "d1:1", "d2:0"]
    texts = ["ATKT allows at most 4 backlogs", "Casual leave is 8 days", "Hostel fee details"]
    bm25_store.rebuild(tmp_path, "kb_global", ids, texts)
    index = bm25_store.Bm25Index.load(tmp_path, "kb_global")
    hits = index.search("how many days of casual leave", 5)
    assert hits[0].id == "d1:1" and all(h.score > 0 for h in hits)
    assert index.search("zebra", 5) == []

    bm25_store.rebuild(tmp_path, "kb_global", ["d2:0"], ["Hostel fee details"])  # swap in
    assert bm25_store.Bm25Index.load(tmp_path, "kb_global").ids == ["d2:0"]
    bm25_store.rebuild(tmp_path, "kb_global", [], [])
    assert bm25_store.Bm25Index.load(tmp_path, "kb_global") is None
    assert not any(p.name.endswith((".tmp", ".old")) for p in tmp_path.iterdir())
