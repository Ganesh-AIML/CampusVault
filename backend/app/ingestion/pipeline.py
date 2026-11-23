"""Ingestion pipeline entry point, called by the worker for one stored file.

Phase 2 scope: open the file and confirm it is readable (page count for PDFs, paragraph count for
DOCX). Phase 3 extends this to parse, OCR, split into sections and chunks, embed and index; the
worker and status handling around it stay the same.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.services.storage import DOCX, PDF


class IngestError(Exception):
    """Expected failure with a safe, user-facing code (stored in documents.error)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class IngestResult:
    pages: int | None
    chunk_count: int


def ingest_file(path: Path, mime: str) -> IngestResult:
    if not path.exists():
        raise IngestError("file_missing")
    if mime == PDF:
        import pymupdf

        try:
            with pymupdf.open(path, filetype="pdf") as pdf:
                return IngestResult(pages=pdf.page_count, chunk_count=0)
        except Exception:
            raise IngestError("unreadable_pdf") from None
    if mime == DOCX:
        import docx

        try:
            docx.Document(str(path))
        except Exception:
            raise IngestError("unreadable_docx") from None
        return IngestResult(pages=None, chunk_count=0)
    raise IngestError("unsupported_type")
