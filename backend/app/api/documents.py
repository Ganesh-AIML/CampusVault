"""Document routes. Faculty manage their private knowledge base at /documents; the admin manages
the global one at /admin/documents. The scope comes from the caller's role, never from input."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict

from app.api.deps import AdminUser, DbSession, FacultyUser, SettingsDep
from app.services import documents as svc

router = APIRouter(tags=["documents"])


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    scope: str
    mime: str
    size_bytes: int
    pages: int | None
    status: str
    error: str | None
    chunk_count: int
    created_at: datetime
    updated_at: datetime


class Queued(BaseModel):
    id: uuid.UUID
    status: str


async def get_queue(request: Request) -> Any:
    """ARQ pool, created on first use so the API still starts (degraded) if Redis is down."""
    from arq.connections import RedisSettings, create_pool

    if getattr(request.app.state, "queue", None) is None:
        settings = request.app.state.settings
        request.app.state.queue = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    return request.app.state.queue


Queue = Annotated[Any, Depends(get_queue)]
Upload = Annotated[UploadFile, File(description="PDF or DOCX")]


# ---- faculty: private knowledge base ----------------------------------------------------


@router.post("/documents", status_code=202)
async def upload_private(
    user: FacultyUser, file: Upload, db: DbSession, settings: SettingsDep, queue: Queue
) -> Queued:
    doc = await svc.create_document(db, queue, settings, file, owner_id=user.id)
    return Queued(id=doc.id, status=doc.status)


@router.get("/documents")
async def list_private(user: FacultyUser, db: DbSession) -> list[DocumentOut]:
    return [DocumentOut.model_validate(d) for d in await svc.list_documents(db, user.id)]


@router.get("/documents/{document_id}")
async def get_private(user: FacultyUser, document_id: uuid.UUID, db: DbSession) -> DocumentOut:
    return DocumentOut.model_validate(await svc.get_document(db, user.id, document_id))


@router.delete("/documents/{document_id}", status_code=204)
async def delete_private(
    user: FacultyUser, document_id: uuid.UUID, db: DbSession, settings: SettingsDep, queue: Queue
) -> Response:
    await svc.delete_document(db, queue, settings, user.id, document_id)
    return Response(status_code=204)


# ---- admin: global knowledge base --------------------------------------------------------


@router.post("/admin/documents", status_code=202)
async def upload_global(
    _: AdminUser, file: Upload, db: DbSession, settings: SettingsDep, queue: Queue
) -> Queued:
    doc = await svc.create_document(db, queue, settings, file, owner_id=None)
    return Queued(id=doc.id, status=doc.status)


@router.get("/admin/documents")
async def list_global(_: AdminUser, db: DbSession) -> list[DocumentOut]:
    return [DocumentOut.model_validate(d) for d in await svc.list_documents(db, None)]


@router.delete("/admin/documents/{document_id}", status_code=204)
async def delete_global(
    _: AdminUser, document_id: uuid.UUID, db: DbSession, settings: SettingsDep, queue: Queue
) -> Response:
    await svc.delete_document(db, queue, settings, None, document_id)
    return Response(status_code=204)
