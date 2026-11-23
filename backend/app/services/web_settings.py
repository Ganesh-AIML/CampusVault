"""Web-search permission state (ADR-008): the admin's college-wide switch, each user's mode
("ask" every time or "always"), and the audit log of what left the machine."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.models import AppSetting, UserSettings, WebSearchAudit

GLOBAL_KEY = "web_search_enabled"


async def web_enabled_globally(db: AsyncSession, settings: Settings) -> bool:
    row = await db.get(AppSetting, GLOBAL_KEY)
    return settings.web_search_enabled if row is None else bool(row.value)


async def set_web_enabled_globally(db: AsyncSession, enabled: bool) -> None:
    stmt = insert(AppSetting).values(key=GLOBAL_KEY, value=enabled)
    await db.execute(
        stmt.on_conflict_do_update(index_elements=[AppSetting.key], set_={"value": enabled})
    )
    await db.commit()


async def get_web_mode(db: AsyncSession, user_id: uuid.UUID) -> str:
    mode = await db.scalar(
        select(UserSettings.web_search_mode).where(UserSettings.user_id == user_id)
    )
    return mode or "ask"


async def set_web_mode(db: AsyncSession, user_id: uuid.UUID, mode: str) -> None:
    stmt = insert(UserSettings).values(user_id=user_id, web_search_mode=mode)
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=[UserSettings.user_id], set_={"web_search_mode": mode}
        )
    )
    await db.commit()


async def audit(
    db: AsyncSession, user_id: uuid.UUID, decision: str, query_sent: str | None
) -> None:
    """decision: auto (mode always) | approved | approved_always | denied | disabled | empty.
    query_sent is stored only when the query actually left the machine."""
    db.add(WebSearchAudit(user_id=user_id, decision=decision, query_sent=query_sent))
    await db.commit()
