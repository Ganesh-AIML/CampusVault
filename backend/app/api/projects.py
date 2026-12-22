"""Project routes (ADR-025, API.md Projects). Faculty only; the owner is always the caller, so
another user's project, or a document in it, is "not found"."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.agent.runtime import get_runtime
from app.api.deps import DbSession, FacultyUser, SettingsDep
from app.api.documents import DocumentOut, Queue, Queued, Upload
from app.services import documents as docs
from app.services import projects as svc

router = APIRouter(tags=["projects"])


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name must not be blank")
        return v


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    created_at: datetime
    updated_at: datetime


@router.get("/projects")
async def list_projects(user: FacultyUser, db: DbSession) -> list[ProjectOut]:
    return [ProjectOut.model_validate(p) for p in await svc.list_projects(db, user.id)]


@router.post("/projects", status_code=201)
async def create_project(user: FacultyUser, body: ProjectIn, db: DbSession) -> ProjectOut:
    return ProjectOut.model_validate(await svc.create_project(db, user.id, body.name))


@router.patch("/projects/{project_id}")
async def rename_project(
    user: FacultyUser, project_id: uuid.UUID, body: ProjectIn, db: DbSession
) -> ProjectOut:
    return ProjectOut.model_validate(await svc.rename_project(db, user.id, project_id, body.name))


@router.delete("/projects/{project_id}", status_code=204)
async def delete_project(
    user: FacultyUser,
    project_id: uuid.UUID,
    db: DbSession,
    settings: SettingsDep,
    queue: Queue,
    request: Request,
) -> Response:
    thread_ids = await svc.delete_project(db, queue, settings, user.id, project_id)
    if thread_ids:  # like DELETE /threads/{id}: drop each thread's LangGraph history too
        runtime = await get_runtime(request.app)
        for tid in thread_ids:
            await runtime.checkpointer.adelete_thread(str(tid))
    return Response(status_code=204)


@router.get("/projects/{project_id}/documents")
async def list_project_documents(
    user: FacultyUser, project_id: uuid.UUID, db: DbSession
) -> list[DocumentOut]:
    project = await svc.get_project(db, user.id, project_id)
    rows = await docs.list_documents(db, user.id, project.id)
    return [DocumentOut.model_validate(d) for d in rows]


@router.post("/projects/{project_id}/documents", status_code=202)
async def upload_project_document(
    user: FacultyUser,
    project_id: uuid.UUID,
    file: Upload,
    db: DbSession,
    settings: SettingsDep,
    queue: Queue,
) -> Queued:
    project = await svc.get_project(db, user.id, project_id)  # 404 before touching the file
    doc = await docs.create_document(db, queue, settings, file, user.id, project.id)
    await svc.touch(db, project.id)
    return Queued(id=doc.id, status=doc.status)


@router.delete("/projects/{project_id}/documents/{document_id}", status_code=204)
async def delete_project_document(
    user: FacultyUser,
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    db: DbSession,
    settings: SettingsDep,
    queue: Queue,
) -> Response:
    project = await svc.get_project(db, user.id, project_id)
    await docs.delete_document(db, queue, settings, user.id, document_id, project.id)
    return Response(status_code=204)
