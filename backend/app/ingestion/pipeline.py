"""Ingestion pipeline for one stored file: parse -> sections -> children -> embed -> index.

The pure part (parse_document) has no I/O besides reading the file, so it is unit-tested
directly. index_document writes the three stores for a document; it is idempotent (old entries
for the document are removed first), which makes a retried job safe.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.ingestion.chunking import Child, Section, TokenCounter, build_sections, split_children
from app.ingestion.loaders import load
from app.retrieval.stores import bm25_store
from app.retrieval.stores.chroma_store import ChromaStore, collection_name


class IngestError(Exception):
    """Expected failure with a safe, user-facing code (stored in documents.error)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ParsedDocument:
    pages: int | None
    ocr_pages: int
    sections: list[Section]
    children: list[Child]


def parse_document(
    path: Path, mime: str, count: TokenCounter, settings: Settings
) -> ParsedDocument:
    if not path.exists():
        raise IngestError("file_missing")
    try:
        loaded = load(path, mime, settings.ocr_dpi)
    except Exception:
        raise IngestError("unreadable_file") from None
    sections = build_sections(loaded)
    children = split_children(sections, count, settings.chunk_tokens, settings.chunk_overlap_tokens)
    if not children:
        raise IngestError("no_text")  # nothing readable, even after OCR
    return ParsedDocument(loaded.pages, loaded.ocr_pages, sections, children)


def chunk_id(document_id: uuid.UUID, index: int) -> str:
    return f"{document_id}:{index}"


def write_indexes(
    chroma: ChromaStore,
    bm25_root: Path,
    owner_id: uuid.UUID | None,
    document_id: uuid.UUID,
    parsed: ParsedDocument,
    section_ids: list[uuid.UUID],
    vectors: Any,
) -> None:
    """Replace this document's chunks in Chroma, then rebuild the scope's BM25 index."""
    name = collection_name(owner_id)
    chroma.delete_document(name, str(document_id))
    by_position = {s.position: s for s in parsed.sections}
    chroma.add(
        name,
        ids=[chunk_id(document_id, c.index) for c in parsed.children],
        embeddings=vectors,
        texts=[c.text for c in parsed.children],
        metadatas=[
            {
                "document_id": str(document_id),
                "section_id": str(section_ids[c.section_position]),
                "page": c.page,
                "heading": by_position[c.section_position].heading,
                "scope": "global" if owner_id is None else "private",
                "chunk_index": c.index,
            }
            for c in parsed.children
        ],
    )
    rebuild_bm25(chroma, bm25_root, owner_id)


def remove_from_indexes(
    chroma: ChromaStore, bm25_root: Path, owner_id: uuid.UUID | None, document_id: uuid.UUID
) -> None:
    chroma.delete_document(collection_name(owner_id), str(document_id))
    rebuild_bm25(chroma, bm25_root, owner_id)


def rebuild_bm25(chroma: ChromaStore, bm25_root: Path, owner_id: uuid.UUID | None) -> None:
    name = collection_name(owner_id)
    ids, texts = chroma.all_chunks(name)
    bm25_store.rebuild(bm25_root, name, ids, texts)
