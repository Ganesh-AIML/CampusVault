"""Knowledge-base versions. Every upload, re-index or delete bumps the version of its scope;
the version is part of every answer-cache key, so cached answers never outlive their sources."""

from __future__ import annotations

import uuid

from sqlalchemy import ColumnElement, and_, false, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Document, KbVersion
from app.retrieval.scope import KbScope

GLOBAL = "global"


def scope_key(owner_id: uuid.UUID | None, project_id: uuid.UUID | None = None) -> str:
    return KbScope.of(owner_id, project_id).key


def readable_scopes(
    user_id: uuid.UUID, is_admin: bool, project_id: uuid.UUID | None = None
) -> list[KbScope]:
    """Scopes one request may read: global, plus the faculty member's private KB, plus the
    project they are chatting in. `project_id` must come from a project row the user owns."""
    if is_admin:
        return [KbScope("global")]
    scopes = [KbScope("global"), KbScope("private", user_id)]
    if project_id is not None:
        scopes.append(KbScope("project", project_id))
    return scopes


def readable_documents(
    user_id: uuid.UUID, is_admin: bool, project_id: uuid.UUID | None = None
) -> ColumnElement[bool]:
    """SQL rule for the documents those scopes contain (same rule as the indexes)."""
    rules: list[ColumnElement[bool]] = []
    for s in readable_scopes(user_id, is_admin, project_id):
        if s.kind == "global":
            rules.append(Document.owner_id.is_(None))
        elif s.kind == "private":
            rules.append(and_(Document.owner_id == user_id, Document.project_id.is_(None)))
        else:
            rules.append(and_(Document.owner_id == user_id, Document.project_id == s.id))
    return or_(*rules) if rules else false()


async def bump_kb_version(db: AsyncSession, key: str) -> int:
    stmt = (
        insert(KbVersion)
        .values(scope_key=key, version=1)
        .on_conflict_do_update(
            index_elements=[KbVersion.scope_key], set_={"version": KbVersion.version + 1}
        )
        .returning(KbVersion.version)
    )
    return (await db.execute(stmt)).scalar_one()


async def get_kb_version(db: AsyncSession, key: str) -> int:
    return (await db.scalar(select(KbVersion.version).where(KbVersion.scope_key == key))) or 0
