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
TEST_CHROMA_URL = os.environ.get("TEST_CHROMA_URL", "http://127.0.0.1:8001")
TEST_CHROMA_DB = "rag_test"  # separate database on the same server: dev data is never touched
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
        bm25_dir=tmp_path / "bm25",
        chroma_url=TEST_CHROMA_URL,
        chroma_database=TEST_CHROMA_DB,
    )


@pytest.fixture
def db_client(db_settings, monkeypatch):
    """App on a clean database seeded with the 4 sample users (password SEED_PASSWORD)."""
    db_url = db_settings.database_url.get_secret_value()
    asyncio.run(_reset_state(db_url, db_settings.redis_url))
    chroma_store(db_settings).drop_all()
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
        # mid-page, so the loader does not take it for a running header
        doc.new_page().insert_text((72, 300), f"{text} (page {i + 1})")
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


def chroma_store(settings: Settings):
    from app.retrieval.stores.chroma_store import ChromaStore

    return ChromaStore(settings.chroma_url, settings.chroma_database)


def fake_embed(texts: list[str], dims: int = 256):
    """Deterministic bag-of-words vectors: similar wording -> similar vectors, no model needed."""
    import hashlib
    import re

    import numpy as np

    out = np.zeros((len(texts), dims), dtype=np.float32)
    for i, t in enumerate(texts):
        for word in re.findall(r"[a-z0-9]+", t.lower()):
            out[i, int(hashlib.md5(word.encode()).hexdigest(), 16) % dims] += 1.0
    norms = np.linalg.norm(out, axis=1, keepdims=True)
    return out / np.where(norms == 0, 1, norms)


def word_count(text: str) -> int:
    return len(text.split())


def run_worker(settings: Settings) -> None:
    """Process every queued job once (ARQ burst mode), like the real worker would, but with a
    fake embedder and tokenizer so tests never load the 2 GB model."""
    from arq.connections import RedisSettings
    from arq.worker import Worker

    from app.worker import ingest_document, purge_document, shutdown, startup

    async def main() -> None:
        worker = Worker(
            functions=[ingest_document, purge_document],
            redis_settings=RedisSettings.from_dsn(settings.redis_url),
            on_startup=startup,
            on_shutdown=shutdown,
            ctx={"settings": settings, "embed": fake_embed, "count_tokens": word_count},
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


SAMPLE_SOURCE = """---
id: demo-rules
title: Demo Examination Rules
scope: global
format: {fmt}
doc_type: policy
issued_by: Office of the Controller of Examinations
issued_on: 2026-06-01
---

# Demo Examination Rules

These rules apply to all students from the academic year 2026-27.

## 1. Attendance

### 1.1 Minimum attendance
A student needs at least 75% attendance in each course to sit for the ESE.

### 1.2 Condonation
The Principal may condone up to 10% on medical grounds.

## 2. ATKT
A student may carry backlogs in at most 4 courses into the next year.

| Backlogs | Result |
|---|---|
| 0 to 4 | ATKT |
| 5 or more | Year drop |
"""


def render_sample(tmp_path, monkeypatch, fmt: str = "pdf", extra: str = ""):
    """Render a small multi-section policy through the corpus generator; returns the path."""
    from scripts import generate_sample_docs as gen

    monkeypatch.setattr(gen, "OUT_DIR", tmp_path / "out")
    src = tmp_path / "src" / "global" / "demo-rules.md"
    src.parent.mkdir(parents=True)
    src.write_text(SAMPLE_SOURCE.format(fmt=fmt) + extra, encoding="utf-8")
    (doc,) = gen.load_corpus(tmp_path / "src")
    entry = gen.render(doc)
    return tmp_path / "out" / entry["path"]


# ---- retrieval fixtures ---------------------------------------------------------------


def overlap_rerank(query: str, texts: list[str]) -> list[float]:
    """Fake cross-encoder: share of query words found in the text."""
    import re

    q = set(re.findall(r"[a-z0-9]+", query.lower()))
    return [len(q & set(re.findall(r"[a-z0-9]+", t.lower()))) / max(len(q), 1) for t in texts]


def retrieve(client, user: dict, query: str, cfg=None):
    import uuid

    from sqlalchemy.ext.asyncio import AsyncSession

    from app.api.deps import AuthUser
    from app.retrieval.retriever import Bm25Cache, Retriever

    settings = client.app.state.settings
    retriever = Retriever(
        chroma_store(settings),
        Bm25Cache(settings.bm25_dir),
        lambda q: fake_embed([q])[0],
        overlap_rerank,
    )
    auth = AuthUser(uuid.UUID(user["id"]), user["email"], user["name"], user["role"])

    async def run():
        engine = create_async_engine(settings.database_url.get_secret_value(), poolclass=NullPool)
        try:
            async with AsyncSession(engine) as db:
                return await retriever.retrieve(db, auth, query, cfg)
        finally:
            await engine.dispose()

    return asyncio.run(run())


@pytest.fixture
def corpus(db_client, tmp_path, monkeypatch):
    """Global rules (admin), Mehta's private minutes with a secret, Shah's private notes."""
    users = {}
    users["admin"] = login(db_client, ADMIN).json()
    rules = render_sample(tmp_path / "g", monkeypatch, "pdf").read_bytes()
    upload(db_client, rules, "rules.pdf", path="/api/admin/documents")
    users["mehta"] = login(db_client, MEHTA).json()
    secret = "\n## 3. Vault\nThe strongroom access code is MANGO-LANTERN-4821.\n"
    mehta_pdf = render_sample(tmp_path / "m", monkeypatch, "pdf", extra=secret).read_bytes()
    users["mehta_doc"] = upload(db_client, mehta_pdf, "minutes.pdf").json()["id"]
    users["shah"] = login(db_client, SHAH).json()
    notes = "\n## 3. Projects\nGroup 7 builds a Marathi speech recogniser for KESTREL-9047.\n"
    shah_pdf = render_sample(tmp_path / "s", monkeypatch, "pdf", extra=notes).read_bytes()
    upload(db_client, shah_pdf, "projects.pdf")
    run_worker(db_client.app.state.settings)
    return users
