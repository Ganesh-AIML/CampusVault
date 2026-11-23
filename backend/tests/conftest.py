import argparse
import asyncio
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.main import create_app

BACKEND = Path(__file__).resolve().parents[1]
# Throwaway database on the docker-compose Postgres (CI overrides these with its services).
BASE_DB_URL = os.environ.get("TEST_DATABASE_URL", "postgresql+asyncpg://rag:rag@127.0.0.1:5433/rag")
TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6379/15")
TEST_DB_NAME = "rag_test"
TEST_JWT_SECRET = "test-only-secret-0123456789abcdef0123456789"
SEED_PASSWORD = "Sample-Pass-2026"


@pytest.fixture
def settings() -> Settings:
    # Defaults point at the local docker-compose services; the developer's .env is never read.
    return Settings(_env_file=None, app_env="test")


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as c:  # "with" runs the lifespan (startup/shutdown)
        yield c


# ---- database-backed tests (marker: db) -------------------------------------------------


async def _recreate_database(base_url: str, name: str) -> None:
    engine = create_async_engine(base_url, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
    finally:
        await engine.dispose()


@pytest.fixture(scope="session")
def test_db_url() -> str:
    from alembic import command
    from alembic.config import Config

    try:
        asyncio.run(_recreate_database(BASE_DB_URL, TEST_DB_NAME))
    except OSError as exc:
        pytest.skip(f"Postgres not reachable ({type(exc).__name__}); run docker compose up -d")
    url = make_url(BASE_DB_URL).set(database=TEST_DB_NAME).render_as_string(hide_password=False)
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.cmd_opts = argparse.Namespace(x=[f"url={url}"])
    command.upgrade(cfg, "head")
    return url


async def _reset_state(db_url: str, redis_url: str) -> None:
    from redis.asyncio import Redis

    engine = create_async_engine(db_url, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            tables = (
                (
                    await conn.execute(
                        text(
                            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                            "AND tablename <> 'alembic_version'"
                        )
                    )
                )
                .scalars()
                .all()
            )
            await conn.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    finally:
        await engine.dispose()
    redis = Redis.from_url(redis_url)
    try:
        await redis.flushdb()
    finally:
        await redis.aclose()


async def _seed(db_url: str) -> None:
    from scripts.seed_users import seed

    engine = create_async_engine(db_url, poolclass=NullPool)
    try:
        await seed(engine)
    finally:
        await engine.dispose()


@pytest.fixture
def db_settings(test_db_url, tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        database_url=test_db_url,
        redis_url=TEST_REDIS_URL,
        jwt_secret=TEST_JWT_SECRET,
        upload_dir=tmp_path / "uploads",
    )


@pytest.fixture
def db_client(db_settings, monkeypatch):
    """App on a clean database seeded with the 4 sample users (password SEED_PASSWORD)."""
    db_url = db_settings.database_url.get_secret_value()
    asyncio.run(_reset_state(db_url, db_settings.redis_url))
    monkeypatch.setenv("SEED_PASSWORD", SEED_PASSWORD)
    asyncio.run(_seed(db_url))
    with TestClient(create_app(db_settings)) as c:
        yield c


def login(client: TestClient, email: str, password: str = SEED_PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


ADMIN = "admin@tcet.example"
MEHTA = "anita.mehta@tcet.example"
SHAH = "rohan.shah@tcet.example"


def make_pdf(text: str = "Sample: not an official TCET document.", pages: int = 1) -> bytes:
    import pymupdf

    doc = pymupdf.open()
    for i in range(pages):
        doc.new_page().insert_text((72, 72), f"{text} (page {i + 1})")
    data = doc.tobytes()
    doc.close()
    return data


def make_docx(text: str = "Sample: not an official TCET document.") -> bytes:
    import io

    import docx

    d = docx.Document()
    d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def upload(client: TestClient, data: bytes, name: str = "notes.pdf", path: str = "/api/documents"):
    return client.post(path, files={"file": (name, data, "application/octet-stream")})


def run_worker(settings: Settings) -> None:
    """Process every queued job once (ARQ burst mode), like the real worker would."""
    from arq.connections import RedisSettings
    from arq.worker import Worker

    from app.worker import ingest_document, shutdown, startup

    async def main() -> None:
        worker = Worker(
            functions=[ingest_document],
            redis_settings=RedisSettings.from_dsn(settings.redis_url),
            on_startup=startup,
            on_shutdown=shutdown,
            ctx={"settings": settings},
            burst=True,
            poll_delay=0.05,
            # True: close() would otherwise send SIGUSR1, which Windows lacks (arq 0.25)
            handle_signals=True,
        )
        try:
            await worker.main()
        finally:
            await worker.close()

    asyncio.run(main())
