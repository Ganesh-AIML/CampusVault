"""Document lifecycle shared by the faculty (/documents) and admin (/admin/documents) routes.

`owner_id` is always taken from the caller (AuthUser), never from the request: None means the
global knowledge base (admin), a user id means that user's private knowledge base. `project_id`
(a project the caller owns, checked by the route first) selects that project's files instead of
the private KB. Every query filters on both in SQL, so another user's document is simply
"not found".
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import UploadFile
from sqlalchemy import ColumnElement, and_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import ApiError, not_found
from app.core.logging import get_logger, log_event
from app.db.models import Document
from app.retrieval.scope import KbScope
from app.services import storage
from app.services.kb import bump_kb_version, scope_key

log = get_logger("documents")
INGEST_JOB = "ingest_document"
PURGE_JOB = "purge_document"


def _owned_by(
    owner_id: uuid.UUID | None, project_id: uuid.UUID | None = None
) -> ColumnElement[bool]:
    owner = Document.owner_id.is_(None) if owner_id is None else Document.owner_id == owner_id
    project = (
        Document.project_id.is_(None) if project_id is None else Document.project_id == project_id
    )
    return and_(owner, project)


async def create_document(
    db: AsyncSession,
    queue: Any,
    settings: Settings,
    upload: UploadFile,
    owner_id: uuid.UUID | None,
    project_id: uuid.UUID | None = None,
) -> Document:
    stored = await storage.save_upload(upload, settings, owner_id, project_id)
    duplicate = await db.scalar(
        select(Document.id).where(_owned_by(owner_id, project_id), Document.sha256 == stored.sha256)
    )
    if duplicate is not None:
        stored.path.unlink(missing_ok=True)
        raise ApiError(409, "duplicate", "This file is already in the knowledge base")

    doc = Document(
        owner_id=owner_id,
        project_id=project_id,
        scope=KbScope.of(owner_id, project_id).kind,
        filename=_display_name(upload.filename),
        stored_name=stored.stored_name,
        mime=stored.mime,
        size_bytes=stored.size_bytes,
        sha256=stored.sha256,
        pages=stored.pages,
        status="queued",
    )
    db.add(doc)
    try:
        await db.commit()
    except IntegrityError:  # same file uploaded twice at the same moment
        await db.rollback()
        stored.path.unlink(missing_ok=True)
        raise ApiError(409, "duplicate", "This file is already in the knowledge base") from None

    await queue.enqueue_job(INGEST_JOB, str(doc.id), _job_id=f"ingest:{doc.id}")
    log_event(
        log,
        "document_queued",
        document_id=str(doc.id),
        scope=doc.scope,
        size_bytes=doc.size_bytes,
        page_count=doc.pages,
    )
    return doc


def _display_name(name: str | None) -> str:
    # keep only the last path component; it is shown to its owner, never used as a path
    base = (name or "document").replace("\\", "/").rsplit("/", 1)[-1].strip()
    return base[:255] or "document"


async def list_documents(
    db: AsyncSession, owner_id: uuid.UUID | None, project_id: uuid.UUID | None = None
) -> list[Document]:
    rows = await db.scalars(
        select(Document).where(_owned_by(owner_id, project_id)).order_by(Document.created_at.desc())
    )
    return list(rows)


async def get_document(
    db: AsyncSession,
    owner_id: uuid.UUID | None,
    document_id: uuid.UUID,
    project_id: uuid.UUID | None = None,
) -> Document:
    doc = await db.scalar(
        select(Document).where(Document.id == document_id, _owned_by(owner_id, project_id))
    )
    if doc is None:
        raise not_found("document")
    return doc


async def delete_document(
    db: AsyncSession,
    queue: Any,
    settings: Settings,
    owner_id: uuid.UUID | None,
    document_id: uuid.UUID,
    project_id: uuid.UUID | None = None,
) -> None:
    """Remove the row (sections cascade), the file and, via the worker, the index entries.
    Retrieval also ignores chunks whose document no longer exists, so the answer is correct
    even before the purge job has run."""
    doc = await get_document(db, owner_id, document_id, project_id)
    await db.delete(doc)
    await bump_kb_version(db, scope_key(owner_id, project_id))
    await db.commit()
    storage.delete_file(settings, owner_id, doc.stored_name, project_id)
    await queue.enqueue_job(
        PURGE_JOB,
        str(owner_id) if owner_id else None,
        str(document_id),
        str(project_id) if project_id else None,
        _job_id=f"purge:{document_id}",
    )
    log_event(log, "document_deleted", document_id=str(document_id), scope=doc.scope)
