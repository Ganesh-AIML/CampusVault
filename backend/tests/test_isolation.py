"""Isolation invariants (SECURITY.md). This file grows every phase and must always pass.

Phase 2: documents API. One faculty member can never see, read or delete another's documents;
the admin manages only the global KB and cannot reach private documents; roles are enforced.
"""

import pytest
from conftest import ADMIN, MEHTA, SHAH, login, make_pdf, upload

pytestmark = pytest.mark.db


@pytest.fixture
def mehta_doc(db_client) -> str:
    login(db_client, MEHTA)
    r = upload(db_client, make_pdf("MANGO-LANTERN-4821 exam cell minutes"), "minutes.pdf")
    assert r.status_code == 202
    return r.json()["id"]


def test_other_faculty_cannot_list_read_or_delete(db_client, mehta_doc):
    login(db_client, SHAH)
    assert db_client.get("/api/documents").json() == []
    r = db_client.get(f"/api/documents/{mehta_doc}")
    assert r.status_code == 404  # 404, not 403: existence is not revealed
    assert db_client.delete(f"/api/documents/{mehta_doc}").status_code == 404

    login(db_client, MEHTA)
    assert db_client.get(f"/api/documents/{mehta_doc}").status_code == 200  # still there


def test_same_file_in_two_private_kbs_is_two_documents(db_client, mehta_doc):
    login(db_client, SHAH)
    r = upload(db_client, make_pdf("MANGO-LANTERN-4821 exam cell minutes"), "minutes.pdf")
    assert r.status_code == 202  # no cross-user duplicate signal (would leak existence)
    assert r.json()["id"] != mehta_doc


def test_admin_cannot_reach_private_documents(db_client, mehta_doc):
    login(db_client, ADMIN)
    assert db_client.get("/api/admin/documents").json() == []
    assert db_client.delete(f"/api/admin/documents/{mehta_doc}").status_code == 404
    assert db_client.get("/api/documents").status_code == 403  # admin has no private KB
    assert db_client.get(f"/api/documents/{mehta_doc}").status_code == 403


def test_faculty_cannot_manage_global_kb(db_client):
    login(db_client, ADMIN)
    global_id = upload(db_client, make_pdf("global"), path="/api/admin/documents").json()["id"]
    login(db_client, MEHTA)
    assert upload(db_client, make_pdf("x"), path="/api/admin/documents").status_code == 403
    assert db_client.get("/api/admin/documents").status_code == 403
    assert db_client.delete(f"/api/admin/documents/{global_id}").status_code == 403
    assert db_client.get(f"/api/documents/{global_id}").status_code == 404


def test_files_are_stored_per_user(db_client, mehta_doc):
    me = login(db_client, MEHTA).json()
    root = db_client.app.state.settings.upload_dir
    files = [p for p in root.rglob("*") if p.is_file()]
    assert files and all(p.parent == root / "users" / me["id"] for p in files)
