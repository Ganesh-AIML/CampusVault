"""End-to-end ingestion: upload -> worker -> sections + Chroma + BM25 -> delete -> purge."""

import asyncio
import uuid

import pytest
from conftest import ADMIN, MEHTA, chroma_store, login, render_sample, run_worker, upload
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.db.models import Section
from app.retrieval.stores.bm25_store import Bm25Index
from app.retrieval.stores.chroma_store import GLOBAL_COLLECTION, collection_name

pytestmark = pytest.mark.db


def section_rows(client, document_id: str) -> list[Section]:
    async def read() -> list[Section]:
        url = client.app.state.settings.database_url.get_secret_value()
        engine = create_async_engine(url, poolclass=NullPool)
        try:
            async with AsyncSession(engine) as db:
                rows = await db.scalars(
                    select(Section)
                    .where(Section.document_id == uuid.UUID(document_id))
                    .order_by(Section.position)
                )
                return list(rows)
        finally:
            await engine.dispose()

    return asyncio.run(read())


def test_ingest_global_pdf_end_to_end(db_client, tmp_path, monkeypatch):
    settings = db_client.app.state.settings
    login(db_client, ADMIN)
    pdf = render_sample(tmp_path, monkeypatch, "pdf").read_bytes()
    doc_id = upload(db_client, pdf, "rules.pdf", path="/api/admin/documents").json()["id"]
    run_worker(settings)

    doc = next(d for d in db_client.get("/api/admin/documents").json() if d["id"] == doc_id)
    assert doc["status"] == "ready" and doc["error"] is None
    assert doc["chunk_count"] > 0 and doc["pages"] == 1

    rows = section_rows(db_client, doc_id)
    headings = [r.heading for r in rows]
    assert "Demo Examination Rules > 1. Attendance > 1.2 Condonation" in headings
    assert all(r.owner_id is None and r.page_start == 1 for r in rows)

    store = chroma_store(settings)
    assert store.count(GLOBAL_COLLECTION) == doc["chunk_count"]
    bm25 = Bm25Index.load(settings.bm25_dir, GLOBAL_COLLECTION)
    hits = bm25.search("condonation medical grounds", 3)
    assert hits and hits[0].id.startswith(doc_id)

    assert db_client.delete(f"/api/admin/documents/{doc_id}").status_code == 204
    run_worker(settings)  # purge job
    assert store.count(GLOBAL_COLLECTION) == 0
    assert Bm25Index.load(settings.bm25_dir, GLOBAL_COLLECTION) is None
    assert section_rows(db_client, doc_id) == []


def test_ingest_private_docx_goes_to_user_collection(db_client, tmp_path, monkeypatch):
    settings = db_client.app.state.settings
    me = login(db_client, MEHTA).json()
    docx = render_sample(tmp_path, monkeypatch, "docx").read_bytes()
    doc_id = upload(db_client, docx, "rules.docx").json()["id"]
    run_worker(settings)
    doc = db_client.get(f"/api/documents/{doc_id}").json()
    assert doc["status"] == "ready" and doc["pages"] is None

    store = chroma_store(settings)
    assert store.count(collection_name(uuid.UUID(me["id"]))) == doc["chunk_count"]
    assert store.count(GLOBAL_COLLECTION) == 0
    assert all(r.owner_id == uuid.UUID(me["id"]) for r in section_rows(db_client, doc_id))


def test_reingest_is_idempotent(db_client, tmp_path, monkeypatch):
    """A retried job must not duplicate chunks or sections."""
    settings = db_client.app.state.settings
    login(db_client, ADMIN)
    pdf = render_sample(tmp_path, monkeypatch, "pdf").read_bytes()
    doc_id = upload(db_client, pdf, path="/api/admin/documents").json()["id"]
    run_worker(settings)
    first = chroma_store(settings).count(GLOBAL_COLLECTION)
    n_sections = len(section_rows(db_client, doc_id))

    async def requeue() -> None:
        from arq.connections import RedisSettings, create_pool

        pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        await pool.enqueue_job("ingest_document", doc_id)
        await pool.aclose()

    asyncio.run(requeue())
    run_worker(settings)
    assert chroma_store(settings).count(GLOBAL_COLLECTION) == first
    assert len(section_rows(db_client, doc_id)) == n_sections
