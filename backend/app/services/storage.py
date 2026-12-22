"""Upload validation and file storage.

Rules (SECURITY.md): only PDF and DOCX, decided by the file's bytes (not its name or the
browser's Content-Type), size capped while streaming, and stored under a server-made uuid name
inside a per-scope folder, so user input never becomes a path.
"""

from __future__ import annotations

import hashlib
import os
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path

from fastapi import UploadFile

from app.core.config import Settings
from app.core.errors import ApiError

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
EXTENSIONS = {".pdf": PDF, ".docx": DOCX}
CHUNK = 1024 * 1024


@dataclass(frozen=True)
class StoredFile:
    path: Path
    stored_name: str
    mime: str
    size_bytes: int
    sha256: str
    pages: int | None


def scope_dir(
    settings: Settings, owner_id: uuid.UUID | None, project_id: uuid.UUID | None = None
) -> Path:
    """uploads/global, uploads/users/<user id> or uploads/projects/<project id>."""
    base = settings.upload_dir.resolve()
    if project_id is not None:
        return base / "projects" / str(project_id)
    return base / "global" if owner_id is None else base / "users" / str(owner_id)


def file_path(
    settings: Settings,
    owner_id: uuid.UUID | None,
    stored_name: str,
    project_id: uuid.UUID | None = None,
) -> Path:
    folder = scope_dir(settings, owner_id, project_id)
    path = (folder / stored_name).resolve()
    if path.parent != folder:  # defence in depth; names are uuids
        raise ValueError("stored name escapes its folder")
    return path


def sniff_mime(path: Path) -> str | None:
    with path.open("rb") as f:
        head = f.read(8)
    if head.startswith(b"%PDF-"):
        return PDF
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(path) as z:
                names = set(z.namelist())
        except zipfile.BadZipFile:
            return None
        if "word/document.xml" in names and "[Content_Types].xml" in names:
            return DOCX
    return None


def count_pages(path: Path, mime: str) -> int | None:
    """PDF page count, or None for DOCX (no fixed pages). Raises ApiError if unreadable."""
    if mime != PDF:
        return None
    import pymupdf

    try:
        # opened from memory: on Windows a failed open by path can leave the file locked
        with pymupdf.open(stream=path.read_bytes(), filetype="pdf") as pdf:
            if pdf.needs_pass:
                raise ApiError(422, "encrypted_pdf", "Password-protected PDFs are not supported")
            if pdf.page_count == 0:
                raise ApiError(422, "unreadable_file", "The file could not be read as a PDF")
            return pdf.page_count
    except ApiError:
        raise
    except Exception:
        raise ApiError(422, "unreadable_file", "The file could not be read as a PDF") from None


async def save_upload(
    upload: UploadFile,
    settings: Settings,
    owner_id: uuid.UUID | None,
    project_id: uuid.UUID | None = None,
) -> StoredFile:
    ext = Path(upload.filename or "").suffix.lower()
    if ext not in EXTENSIONS:
        raise ApiError(415, "unsupported_type", "Only PDF and DOCX files are accepted")

    folder = scope_dir(settings, owner_id, project_id)
    folder.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}{ext}"
    final = file_path(settings, owner_id, stored_name, project_id)
    tmp = final.with_suffix(final.suffix + ".part")
    digest, size = hashlib.sha256(), 0
    try:
        with tmp.open("wb") as out:
            while chunk := await upload.read(CHUNK):
                size += len(chunk)
                if size > settings.max_upload_bytes:
                    raise ApiError(
                        413, "file_too_large", f"Files are limited to {settings.max_upload_mb} MB"
                    )
                digest.update(chunk)
                out.write(chunk)
        if size == 0:
            raise ApiError(422, "empty_file", "The file is empty")
        mime = sniff_mime(tmp)
        if mime != EXTENSIONS[ext]:
            raise ApiError(415, "unsupported_type", "The file content is not a valid PDF or DOCX")
        pages = count_pages(tmp, mime)
        if pages is not None and pages > settings.max_upload_pages:
            raise ApiError(
                413, "too_many_pages", f"Files are limited to {settings.max_upload_pages} pages"
            )
        os.replace(tmp, final)
    finally:
        tmp.unlink(missing_ok=True)
    return StoredFile(final, stored_name, mime, size, digest.hexdigest(), pages)


def delete_file(
    settings: Settings,
    owner_id: uuid.UUID | None,
    stored_name: str,
    project_id: uuid.UUID | None = None,
) -> None:
    file_path(settings, owner_id, stored_name, project_id).unlink(missing_ok=True)


def delete_project_dir(settings: Settings, project_id: uuid.UUID) -> None:
    """Remove a deleted project's upload folder (and anything left in it)."""
    import shutil

    shutil.rmtree(scope_dir(settings, None, project_id), ignore_errors=True)
