"""Documents API: upload validation, storage, worker status transitions, delete."""

import asyncio

import pytest
from conftest import ADMIN, MEHTA, login, make_docx, make_pdf, run_worker, upload
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.services.kb import get_kb_version

pytestmark = pytest.mark.db


def kb_version(client, key: str) -> int:
    async def read() -> int:
        url = client.app.state.settings.database_url.get_secret_value()
        engine = create_async_engine(url, poolclass=NullPool)
        try:
            from sqlalchemy.ext.asyncio import AsyncSession

            async with AsyncSession(engine) as db:
                return await get_kb_version(db, key)
        finally:
            await engine.dispose()

    return asyncio.run(read())


def test_upload_queue_and_ingest_pdf(db_client):
    me = login(db_client, MEHTA).json()
    r = upload(db_client, make_pdf(pages=3), "UT1 marks.pdf")
    assert r.status_code == 202, r.text
    doc_id = r.json()["id"]
    assert r.json()["status"] == "queued"

    listed = db_client.get("/api/documents").json()
    assert [d["id"] for d in listed] == [doc_id]
    assert listed[0]["filename"] == "UT1 marks.pdf" and listed[0]["pages"] == 3

    # stored under a server-made name in the owner's folder, never the client's filename
    folder = db_client.app.state.settings.upload_dir / "users" / me["id"]
    files = list(folder.iterdir())
    assert len(files) == 1 and files[0].suffix == ".pdf" and "UT1" not in files[0].name

    run_worker(db_client.app.state.settings)
    doc = db_client.get(f"/api/documents/{doc_id}").json()
    assert doc["status"] == "ready" and doc["error"] is None
    assert kb_version(db_client, f"user:{me['id']}") == 1


def test_docx_upload(db_client):
    login(db_client, MEHTA)
    r = upload(db_client, make_docx(), "lesson plan.docx")
    assert r.status_code == 202
    run_worker(db_client.app.state.settings)
    doc = db_client.get(f"/api/documents/{r.json()['id']}").json()
    assert doc["status"] == "ready" and doc["pages"] is None


@pytest.mark.parametrize(
    ("data", "name", "status", "code"),
    [
        (b"just some text", "notes.txt", 415, "unsupported_type"),
        (b"MZ\x90\x00 not a pdf", "notes.pdf", 415, "unsupported_type"),  # renamed .exe
        (make_pdf(), "notes.docx", 415, "unsupported_type"),  # extension does not match bytes
        (b"%PDF-1.7 truncated garbage", "notes.pdf", 422, "unreadable_file"),
        (b"", "empty.pdf", 422, "empty_file"),
    ],
)
def test_rejects_bad_files(db_client, data, name, status, code):
    login(db_client, MEHTA)
    r = upload(db_client, data, name)
    assert r.status_code == status, r.text
    assert r.json()["detail"]["code"] == code
    assert db_client.get("/api/documents").json() == []
    folder = db_client.app.state.settings.upload_dir
    assert not any(p.is_file() for p in folder.rglob("*"))  # nothing left behind


def test_size_and_page_limits(db_client):
    login(db_client, MEHTA)
    settings = db_client.app.state.settings
    settings.max_upload_pages = 2
    r = upload(db_client, make_pdf(pages=3))
    assert r.status_code == 413 and r.json()["detail"]["code"] == "too_many_pages"
    settings.max_upload_mb = 1
    big = make_pdf() + b"%" + b"0" * (1024 * 1024)
    r = upload(db_client, big)
    assert r.status_code == 413 and r.json()["detail"]["code"] == "file_too_large"


def test_duplicate_in_same_kb_is_rejected(db_client):
    login(db_client, MEHTA)
    data = make_pdf("same file")
    assert upload(db_client, data).status_code == 202
    r = upload(db_client, data, "copy.pdf")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "duplicate"


def test_delete_removes_row_and_file_and_bumps_version(db_client):
    me = login(db_client, MEHTA).json()
    doc_id = upload(db_client, make_pdf()).json()["id"]
    assert db_client.delete(f"/api/documents/{doc_id}").status_code == 204
    assert db_client.get(f"/api/documents/{doc_id}").status_code == 404
    assert not any(db_client.app.state.settings.upload_dir.rglob("*.pdf"))
    assert kb_version(db_client, f"user:{me['id']}") == 1
    run_worker(db_client.app.state.settings)  # the queued job finds nothing and exits cleanly


def test_worker_marks_broken_file_failed(db_client):
    login(db_client, MEHTA)
    doc_id = upload(db_client, make_pdf()).json()["id"]
    for f in db_client.app.state.settings.upload_dir.rglob("*.pdf"):
        f.unlink()  # file vanished between upload and ingestion
    run_worker(db_client.app.state.settings)
    doc = db_client.get(f"/api/documents/{doc_id}").json()
    assert doc["status"] == "failed" and doc["error"] == "file_missing"


def test_admin_uploads_to_global_kb(db_client):
    login(db_client, ADMIN)
    r = upload(db_client, make_pdf("global rules"), "rules.pdf", path="/api/admin/documents")
    assert r.status_code == 202
    listed = db_client.get("/api/admin/documents").json()
    assert listed[0]["scope"] == "global"
    assert (db_client.app.state.settings.upload_dir / "global").is_dir()
    run_worker(db_client.app.state.settings)
    assert kb_version(db_client, "global") == 1


def test_requires_login(db_client):
    assert upload(db_client, make_pdf()).status_code == 401
    assert db_client.get("/api/documents").status_code == 401
