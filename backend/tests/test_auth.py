"""Auth: Argon2 + JWT cookie, identity only from the verified token, login rate limit."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from conftest import SEED_PASSWORD, TEST_JWT_SECRET, login
from sqlalchemy import update
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.core.security import (
    COOKIE_NAME,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.db.models import User

MEHTA = "anita.mehta@tcet.example"


# ---- unit: no database ----------------------------------------------------------------


def test_password_hashing():
    h = hash_password("correct horse")
    assert h.startswith("$argon2id$")
    assert verify_password(h, "correct horse")
    assert not verify_password(h, "wrong")
    assert not verify_password(None, "not-a-real-password")  # unknown user never passes
    assert not verify_password("garbage", "x")


def test_token_roundtrip_and_rejections():
    s = Settings(_env_file=None, app_env="test", jwt_secret=TEST_JWT_SECRET)
    uid = uuid.uuid4()
    claims = decode_access_token(create_access_token(uid, "faculty", s), s)
    assert claims and claims["sub"] == str(uid) and claims["role"] == "faculty"

    other = Settings(_env_file=None, app_env="test", jwt_secret="another-secret-" + "x" * 32)
    assert decode_access_token(create_access_token(uid, "faculty", other), s) is None
    expired = jwt.encode(
        {
            "sub": str(uid),
            "iat": datetime.now(UTC) - timedelta(hours=2),
            "exp": datetime.now(UTC) - timedelta(hours=1),
        },
        TEST_JWT_SECRET,
        algorithm="HS256",
    )
    assert decode_access_token(expired, s) is None
    unsigned = jwt.encode({"sub": str(uid), "iat": 0, "exp": 2**31}, None, algorithm="none")
    assert decode_access_token(unsigned, s) is None


# ---- API: database + redis ------------------------------------------------------------


@pytest.mark.db
def test_login_sets_strict_httponly_cookie(db_client):
    r = login(db_client, "  Anita.Mehta@TCET.example ")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["name"] == "Prof. Anita Mehta" and body["role"] == "faculty"
    assert "password" not in r.text and "hash" not in r.text
    cookie = r.headers["set-cookie"].lower()
    assert f"{COOKIE_NAME}=" in cookie
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/api" in cookie

    me = db_client.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["email"] == MEHTA


@pytest.mark.db
@pytest.mark.parametrize(
    ("email", "password"), [(MEHTA, "wrong-password"), ("nobody@tcet.example", SEED_PASSWORD)]
)
def test_bad_login_is_401_with_same_message(db_client, email, password):
    r = login(db_client, email, password)
    assert r.status_code == 401
    assert r.json() == {
        "detail": {"code": "invalid_credentials", "message": "Wrong email or password"}
    }


@pytest.mark.db
def test_me_requires_valid_cookie(db_client):
    assert db_client.get("/api/auth/me").status_code == 401
    db_client.cookies.set(COOKIE_NAME, "not-a-jwt", path="/api")
    assert db_client.get("/api/auth/me").json()["detail"]["code"] == "unauthenticated"
    # a well-signed token for a user id that does not exist
    forged = create_access_token(uuid.uuid4(), "admin", db_client.app.state.settings)
    db_client.cookies.set(COOKIE_NAME, forged, path="/api")
    assert db_client.get("/api/auth/me").status_code == 401


@pytest.mark.db
def test_identity_comes_from_cookie_not_request(db_client):
    login(db_client, MEHTA)
    r = db_client.get(
        "/api/auth/me",
        params={"user_id": str(uuid.uuid4())},
        headers={"X-User-Id": str(uuid.uuid4())},
    )
    assert r.json()["email"] == MEHTA


@pytest.mark.db
def test_disabled_user_is_rejected_on_next_request(db_client):
    assert login(db_client, MEHTA).status_code == 200

    async def disable() -> None:
        url = db_client.app.state.settings.database_url.get_secret_value()
        engine = create_async_engine(url, poolclass=NullPool)
        async with engine.begin() as conn:
            await conn.execute(update(User).where(User.email == MEHTA).values(is_active=False))
        await engine.dispose()

    asyncio.run(disable())
    assert db_client.get("/api/auth/me").status_code == 401
    assert login(db_client, MEHTA).status_code == 401


@pytest.mark.db
def test_logout_clears_cookie(db_client):
    login(db_client, MEHTA)
    r = db_client.post("/api/auth/logout")
    assert r.status_code == 204
    assert (
        'access_token=""' in r.headers["set-cookie"]
        or "max-age=0" in r.headers["set-cookie"].lower()
    )
    assert db_client.get("/api/auth/me").status_code == 401


@pytest.mark.db
def test_login_rate_limit_per_account(db_client):
    for _ in range(5):
        assert login(db_client, MEHTA, "wrong").status_code == 401
    r = login(db_client, MEHTA)  # even the right password is refused for now
    assert r.status_code == 429
    assert r.json()["detail"]["code"] == "too_many_attempts"
    assert "retry-after" in r.headers
    assert login(db_client, "rohan.shah@tcet.example").status_code == 200  # others unaffected
