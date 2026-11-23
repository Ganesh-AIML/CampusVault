"""Knowledge-base versions. Every upload, re-index or delete bumps the version of its scope;
the version is part of every answer-cache key, so cached answers never outlive their sources."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import KbVersion

GLOBAL = "global"


def scope_key(owner_id: uuid.UUID | None) -> str:
    return GLOBAL if owner_id is None else f"user:{owner_id}"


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
