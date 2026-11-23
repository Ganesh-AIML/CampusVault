"""Login, logout and "who am I". The token lives in an httpOnly, SameSite=Strict cookie, so page
JavaScript cannot read it and other sites cannot make the browser send it (CSRF)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession, SettingsDep
from app.core import rate_limit
from app.core.errors import ApiError
from app.core.logging import get_logger, log_event
from app.core.security import COOKIE_NAME, create_access_token, verify_password
from app.db.models import User

router = APIRouter(prefix="/auth", tags=["auth"])
log = get_logger("auth")

WINDOW_S = 15 * 60
MAX_FAILS_PER_ACCOUNT = 5
MAX_FAILS_PER_IP = 20
BAD_LOGIN = ApiError(401, "invalid_credentials", "Wrong email or password")


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    role: str


@router.post("/login")
async def login(
    body: LoginIn, request: Request, response: Response, db: DbSession, settings: SettingsDep
) -> UserOut:
    redis = request.app.state.redis
    email = body.email.strip().lower()
    ip = request.client.host if request.client else "unknown"
    if await rate_limit.is_limited(
        redis, "login_acct", email, MAX_FAILS_PER_ACCOUNT
    ) or await rate_limit.is_limited(redis, "login_ip", ip, MAX_FAILS_PER_IP):
        log_event(log, "login_rate_limited", status=429)
        raise ApiError(
            429,
            "too_many_attempts",
            "Too many failed logins, try again later",
            headers={"Retry-After": str(WINDOW_S)},
        )

    user = await db.scalar(select(User).where(User.email == email))
    ok = verify_password(user.password_hash if user else None, body.password)
    if not ok or user is None or not user.is_active:
        await rate_limit.hit(redis, "login_acct", email, WINDOW_S)
        await rate_limit.hit(redis, "login_ip", ip, WINDOW_S)
        log_event(log, "login_failed", status=401)
        raise BAD_LOGIN

    await rate_limit.reset(redis, "login_acct", email)
    token = create_access_token(user.id, user.role, settings)
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=settings.jwt_expire_minutes * 60,
        httponly=True,
        samesite="strict",
        secure=settings.app_env == "prod",  # browsers drop Secure cookies on plain http dev
        path="/api",
    )
    log_event(log, "login_ok", user_id=str(user.id), role=user.role)
    return UserOut(id=user.id, name=user.name, email=user.email, role=user.role)


@router.post("/logout", status_code=204)
async def logout(response: Response) -> Response:
    response.delete_cookie(COOKIE_NAME, path="/api", httponly=True, samesite="strict")
    response.status_code = 204
    return response


@router.get("/me")
async def me(user: CurrentUser) -> UserOut:
    return UserOut(id=user.id, name=user.name, email=user.email, role=user.role)
