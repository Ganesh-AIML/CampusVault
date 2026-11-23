"""Request dependencies. `AuthUser` is the only way route code learns who is calling: it comes
from the verified cookie token plus a fresh database lookup, never from the request body or query.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import ApiError
from app.core.security import COOKIE_NAME, decode_access_token
from app.db.models import User


@dataclass(frozen=True)
class AuthUser:
    id: uuid.UUID
    email: str
    name: str
    role: str

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def scope_key(self) -> str:
        """Key of this user's private knowledge base (caches, KB versions, indexes)."""
        return f"user:{self.id}"


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessionmaker() as session:
        yield session


SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
DbSession = Annotated[AsyncSession, Depends(get_db)]

UNAUTHENTICATED = ApiError(401, "unauthenticated", "Login required")


async def get_current_user(request: Request, db: DbSession, settings: SettingsDep) -> AuthUser:
    token = request.cookies.get(COOKIE_NAME)
    claims = decode_access_token(token, settings) if token else None
    if claims is None:
        raise UNAUTHENTICATED
    try:
        user_id = uuid.UUID(claims["sub"])
    except ValueError:
        raise UNAUTHENTICATED from None
    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise UNAUTHENTICATED
    request.state.user_id = user.id  # for request logging (ids only)
    return AuthUser(id=user.id, email=user.email, name=user.name, role=user.role)


CurrentUser = Annotated[AuthUser, Depends(get_current_user)]


async def require_admin(user: CurrentUser) -> AuthUser:
    if not user.is_admin:
        raise ApiError(403, "forbidden", "Admin only")
    return user


AdminUser = Annotated[AuthUser, Depends(require_admin)]


async def require_faculty(user: CurrentUser) -> AuthUser:
    # the admin manages the global KB only and has no private KB (and cannot see faculty ones)
    if user.role != "faculty":
        raise ApiError(403, "forbidden", "Faculty only")
    return user


FacultyUser = Annotated[AuthUser, Depends(require_faculty)]
