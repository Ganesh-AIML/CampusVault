"""Admin: user accounts and aggregate stats (API.md Admin). Admin role only.

SECURITY.md: the admin cannot read faculty documents or chats. These routes return account
fields and counts only, never document text, file names of private or project files, messages
or anything per user beyond the account itself.
"""

from __future__ import annotations

import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminUser, DbSession
from app.core.errors import ApiError, not_found
from app.core.logging import get_logger, log_event
from app.core.security import hash_password
from app.db.models import Document, QueryLog, User, UserSettings

router = APIRouter(prefix="/admin", tags=["admin"])
log = get_logger("admin")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
STATS_WINDOW = timedelta(days=7)


class AdminUserOut(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    role: str
    disabled: bool
    created_at: datetime
    temp_password: str | None = None  # only right after create or reset, shown once


def user_out(u: User, temp_password: str | None = None) -> AdminUserOut:
    return AdminUserOut(
        id=u.id,
        email=u.email,
        name=u.name,
        role=u.role,
        disabled=not u.is_active,
        created_at=u.created_at,
        temp_password=temp_password,
    )


class NewUserIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    name: str = Field(min_length=1, max_length=120)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not EMAIL.match(v):
            raise ValueError("not a valid email address")
        return v

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name must not be blank")
        return v


class UserPatchIn(BaseModel):
    disabled: bool | None = None
    reset_password: bool = False


def temp_password() -> str:
    return secrets.token_urlsafe(12)  # ~72 bits; stored only as an Argon2id hash


@router.get("/users", response_model_exclude_none=True)
async def list_users(_: AdminUser, db: DbSession) -> list[AdminUserOut]:
    rows = await db.scalars(select(User).order_by(User.created_at))
    return [user_out(u) for u in rows]


@router.post("/users", status_code=201)
async def create_user(_: AdminUser, body: NewUserIn, db: DbSession) -> AdminUserOut:
    if await db.scalar(select(User.id).where(User.email == body.email)) is not None:
        raise ApiError(409, "email_taken", "A user with this email already exists")
    password = temp_password()
    user = User(
        email=body.email,
        name=body.name,
        role="faculty",
        is_active=True,
        password_hash=hash_password(password),
    )
    db.add(user)
    try:
        await db.flush()
        db.add(UserSettings(user_id=user.id, web_search_mode="ask"))
        await db.commit()
    except IntegrityError:  # same email created at the same moment
        await db.rollback()
        raise ApiError(409, "email_taken", "A user with this email already exists") from None
    await db.refresh(user)
    log_event(log, "user_created", user_id=str(user.id))
    return user_out(user, password)


@router.patch("/users/{user_id}", response_model_exclude_none=True)
async def patch_user(
    admin: AdminUser, user_id: uuid.UUID, body: UserPatchIn, db: DbSession
) -> AdminUserOut:
    user = await db.get(User, user_id)
    if user is None:
        raise not_found("user")
    if body.disabled is True and user.id == admin.id:
        raise ApiError(422, "cannot_disable_self", "You cannot disable your own account")
    password = None
    if body.disabled is not None:
        user.is_active = not body.disabled  # deps rejects a disabled user's existing sessions
    if body.reset_password:
        password = temp_password()
        user.password_hash = hash_password(password)
    await db.commit()
    await db.refresh(user)
    log_event(
        log,
        "user_updated",
        user_id=str(user.id),
        disabled=not user.is_active,
        password_reset=body.reset_password,
    )
    return user_out(user, password)


class UserCounts(BaseModel):
    faculty: int
    disabled: int


class DocumentCounts(BaseModel):
    global_: int = Field(serialization_alias="global")
    private: int
    project: int
    by_status: dict[str, int]


class QueryCounts(BaseModel):
    last_7_days: int
    by_route: dict[str, int]
    cache_hit_rate: float
    p50_latency_ms: int


class Stats(BaseModel):
    users: UserCounts
    documents: DocumentCounts
    queries: QueryCounts


@router.get("/stats", response_model_by_alias=True)
async def stats(_: AdminUser, db: DbSession) -> Stats:
    """Aggregate counts only. Query stats cover the last 7 days; with no queries the rate and
    the median latency are 0."""
    faculty = await db.scalar(select(func.count()).where(User.role == "faculty")) or 0
    disabled = await db.scalar(select(func.count()).where(User.is_active.is_(False))) or 0

    by_scope = dict(
        (await db.execute(select(Document.scope, func.count()).group_by(Document.scope))).all()
    )
    by_status = dict(
        (await db.execute(select(Document.status, func.count()).group_by(Document.status))).all()
    )

    since = datetime.now(UTC) - STATS_WINDOW
    recent = QueryLog.created_at >= since
    total, hits, p50 = (
        await db.execute(
            select(
                func.count(),
                func.count().filter(QueryLog.cache_hit.is_(True)),
                func.percentile_cont(0.5).within_group(QueryLog.latency_ms),
            ).where(recent)
        )
    ).one()
    by_route = dict(
        (
            await db.execute(
                select(QueryLog.route, func.count()).where(recent).group_by(QueryLog.route)
            )
        ).all()
    )
    return Stats(
        users=UserCounts(faculty=faculty, disabled=disabled),
        documents=DocumentCounts(
            global_=by_scope.get("global", 0),
            private=by_scope.get("private", 0),
            project=by_scope.get("project", 0),
            by_status=by_status,
        ),
        queries=QueryCounts(
            last_7_days=total,
            by_route=by_route,
            cache_hit_rate=round(hits / total, 4) if total else 0.0,
            p50_latency_ms=round(p50) if p50 is not None else 0,
        ),
    )
