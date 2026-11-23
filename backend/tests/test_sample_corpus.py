"""Sample corpus generator: parsing, validation rules, rendering, and the real corpus."""

import pytest

from scripts import generate_sample_docs as gen

GOOD = """---
id: demo-policy   # comment is ignored
title: Demo Policy
scope: global
format: pdf
doc_type: policy
issued_by: Office of the Registrar
issued_on: 2026-06-01
---

# Demo Policy

Intro line one
continues here.

## 1. Scope
Applies to **all** faculty and *visiting* staff.

### 1.1 Definitions
- CL: casual leave
- ML: medical leave

## 2. Limits
| Leave | Days |
|---|---|
| CL | 8 |

1. Apply on TCET-ERP.
2. Wait for approval.
"""


def write(tmp_path, rel, text):
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_front_matter_and_blocks():
    meta, body = gen.split_front_matter(GOOD)
    assert meta["id"] == "demo-policy"
    kinds = [b.kind for b in gen.parse_blocks(body)]
    assert kinds == ["h1", "p", "h2", "p", "h3", "ul", "h2", "table", "ol"]
    blocks = gen.parse_blocks(body)
    assert blocks[1].text == "Intro line one continues here."
    assert blocks[7].rows == [["Leave", "Days"], ["CL", "8"]]


def test_inline_runs():
    assert gen.inline_runs("a **b** *c*") == [
        ("a ", False, False),
        ("b", True, False),
        (" ", False, False),
        ("c", False, True),
    ]


def test_valid_doc_passes(tmp_path):
    write(tmp_path, "global/demo-policy.md", GOOD)
    docs = gen.load_corpus(tmp_path)
    assert gen.validate(docs, tmp_path) == []
    assert docs[0].sections() == [("1", "Scope"), ("1.1", "Definitions"), ("2", "Limits")]


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (("## 2. Limits", "## Limits"), "must look like '## N. Heading'"),
        (("### 1.1 Definitions", "### 2.1 Definitions"), "not under section 1"),
        (("Intro line one", "Intro — line one"), "em or en dash"),
        (("Intro line one", "Mail a.b@gmail.com"), "must use @tcet.example"),
        (("Intro line one", "Code KESTREL-9047"), "belongs only in"),
        (("Intro line one", "Price ₹ 500"), "cannot render"),
        (("id: demo-policy", "id: other-name"), "must equal the file name"),
    ],
)
def test_validation_catches(tmp_path, change, expected):
    write(tmp_path, "global/demo-policy.md", GOOD.replace(*change))
    errors = gen.validate(gen.load_corpus(tmp_path), tmp_path)
    assert any(expected in e for e in errors), errors


def test_private_doc_must_sit_in_owner_folder(tmp_path):
    text = GOOD.replace("scope: global", "scope: private\nowner: faculty_shah")
    write(tmp_path, "private/faculty_iyer/demo-policy.md", text)
    errors = gen.validate(gen.load_corpus(tmp_path), tmp_path)
    assert any("matching owner" in e for e in errors)


def test_real_corpus_is_valid():
    docs = gen.load_corpus()
    assert docs, "corpus/ is empty"
    assert gen.validate(docs) == []
    owners = {d.id: d.meta.get("owner") for d in docs}
    for doc_id in gen.SECRET_PHRASES.values():
        assert owners.get(doc_id), f"{doc_id} must exist and be private"


@pytest.mark.parametrize("fmt", ["pdf", "docx", "scanned_pdf"])
def test_render(tmp_path, monkeypatch, fmt):
    pymupdf = pytest.importorskip("pymupdf")
    monkeypatch.setattr(gen, "OUT_DIR", tmp_path / "out")
    write(tmp_path, "global/demo-policy.md", GOOD.replace("format: pdf", f"format: {fmt}"))
    (doc,) = gen.load_corpus(tmp_path)
    entry = gen.render(doc)
    out = tmp_path / "out" / entry["path"]
    assert out.exists()
    assert entry["sha256"] and entry["format"] == fmt
    if fmt == "docx":
        assert [s["page"] for s in entry["sections"]] == [None, None, None]
        return
    assert entry["pages"] == 1
    assert [s["page"] for s in entry["sections"]] == [1, 1, 1]
    # flags=0 expands typographic ligatures (fi, ffi), as ingestion must; real PDFs have them too
    text = pymupdf.open(out)[0].get_text(flags=0)
    if fmt == "pdf":
        assert gen.SAMPLE_NOTICE in text and "1.1 Definitions" in text
    else:
        assert text.strip() == ""  # image only: needs OCR, like a real scan
