"""Projects (ADR-025): a faculty member's workspace of chats and files.

Every query filters on the caller's id, so another user's project is "not found" (404, not 403).
A project's files live in their own scope (app/retrieval/scope.py): `kb_project_<hex>` Chroma
collection and BM25 index, uploads/projects/<id>/ folder and `project:<id>` KB version.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import not_found
from app.core.logging import get_logger, log_event
from app.db.models import Document, Project, Thread
from app.services import storage
from app.services.kb import bump_kb_version, scope_key

log = get_logger("projects")
PURGE_PROJECT_JOB = "purge_project"


async def list_projects(db: AsyncSession, owner_id: uuid.UUID) -> list[Project]:
    rows = await db.scalars(
        select(Project).where(Project.owner_id == owner_id).order_by(Project.updated_at.desc())
    )
    return list(rows)


async def get_project(db: AsyncSession, owner_id: uuid.UUID, project_id: uuid.UUID) -> Project:
    project = await db.scalar(
        select(Project).where(Project.id == project_id, Project.owner_id == owner_id)
    )
    if project is None:
        raise not_found("project")
    return project


async def create_project(db: AsyncSession, owner_id: uuid.UUID, name: str) -> Project:
    project = Project(owner_id=owner_id, name=name)
    db.add(project)
    await db.commit()
    await db.refresh(project)
    log_event(log, "project_created", project_id=str(project.id))
    return project


async def rename_project(
    db: AsyncSession, owner_id: uuid.UUID, project_id: uuid.UUID, name: str
) -> Project:
    project = await get_project(db, owner_id, project_id)
    project.name = name
    await db.commit()
    await db.refresh(project)
    return project


async def touch(db: AsyncSession, project_id: uuid.UUID) -> None:
    """Move the project to the top of the list (new file or chat activity)."""
    await db.execute(update(Project).where(Project.id == project_id).values(updated_at=func.now()))
    await db.commit()


async def delete_project(
    db: AsyncSession,
    queue: Any,
    settings: Settings,
    owner_id: uuid.UUID,
    project_id: uuid.UUID,
) -> list[uuid.UUID]:
    """Delete the project with its threads (messages cascade) and documents (sections
    cascade), its files, and, via the worker, its whole Chroma collection and BM25 index.
    Returns the deleted thread ids so the caller can remove their LangGraph checkpoints."""
    project = await get_project(db, owner_id, project_id)
    thread_ids = list(
        await db.scalars(
            select(Thread.id).where(Thread.project_id == project.id, Thread.user_id == owner_id)
        )
    )
    await db.execute(delete(Thread).where(Thread.project_id == project.id))
    await db.execute(delete(Document).where(Document.project_id == project.id))
    await db.delete(project)
    await bump_kb_version(db, scope_key(owner_id, project.id))
    await db.commit()
    storage.delete_project_dir(settings, project.id)
    await queue.enqueue_job(
        PURGE_PROJECT_JOB, str(project.id), _job_id=f"purge_project:{project.id}"
    )
    log_event(log, "project_deleted", project_id=str(project.id), threads=len(thread_ids))
    return thread_ids
