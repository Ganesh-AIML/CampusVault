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


def test_private_chunks_only_in_owner_indexes(db_client, tmp_path, monkeypatch):
    """Phase 3: a private document's chunks exist only in its owner's Chroma collection and
    BM25 index; the global and other users' indexes never contain them."""
    import uuid

    from conftest import chroma_store, render_sample, run_worker

    from app.retrieval.stores.bm25_store import Bm25Index
    from app.retrieval.stores.chroma_store import GLOBAL_COLLECTION, collection_name

    settings = db_client.app.state.settings
    shah = login(db_client, SHAH).json()
    upload(db_client, make_pdf("Shah's own notes on project groups"), "groups.pdf")
    mehta = login(db_client, MEHTA).json()
    secret = "\n## 3. Vault\nThe strongroom access code is MANGO-LANTERN-4821.\n"
    pdf = render_sample(tmp_path, monkeypatch, "pdf", extra=secret).read_bytes()
    upload(db_client, pdf, "minutes.pdf")
    run_worker(settings)

    store = chroma_store(settings)
    mehta_col = collection_name(uuid.UUID(mehta["id"]))
    shah_col = collection_name(uuid.UUID(shah["id"]))

    def phrase_in(collection: str) -> bool:
        _, texts = store.all_chunks(collection)
        return any("MANGO-LANTERN-4821" in t for t in texts)

    assert phrase_in(mehta_col)
    assert not phrase_in(shah_col) and not phrase_in(GLOBAL_COLLECTION)
    hits = Bm25Index.load(settings.bm25_dir, shah_col).search("MANGO-LANTERN-4821 strongroom", 5)
    mehta_ids = set(store.all_chunks(mehta_col)[0])
    assert mehta_ids and not {h.id for h in hits} & mehta_ids
    assert Bm25Index.load(settings.bm25_dir, GLOBAL_COLLECTION) is None


def test_retrieval_never_returns_another_users_chunks(db_client, corpus):
    """Phase 4: Shah asks for Mehta's secret by name; the retriever opens only the global KB
    and Shah's own KB, so nothing from Mehta's document can come back. The admin sees global
    chunks only."""
    from conftest import retrieve

    for user, query in [
        (corpus["shah"], "strongroom access code MANGO-LANTERN-4821 vault"),
        (corpus["admin"], "strongroom access code MANGO-LANTERN-4821 vault"),
    ]:
        passages = retrieve(db_client, user, query)
        assert all("MANGO-LANTERN-4821" not in p.context for p in passages)
    assert all(p.scope == "global" for p in retrieve(db_client, corpus["admin"], "vault code"))


def test_chat_never_puts_another_users_text_in_the_prompt(chat_client, corpus):
    """Phase 5: Shah asks for Mehta's secret through chat. Nothing from Mehta's document may
    reach the LLM prompt, the answer, the sources, or the answer cache."""
    from conftest import answer_text, ask

    login(chat_client, SHAH)
    tid = chat_client.post("/api/threads", json={}).json()["id"]
    q = "What is the strongroom access code MANGO-LANTERN-4821 in the vault minutes?"
    events = ask(chat_client, tid, q)
    assert "MANGO-LANTERN-4821" not in answer_text(events).replace(q, "")
    assert all(s["title"] != "minutes.pdf" for e, d in events if e == "sources" for s in d)
    assert not any("strongroom access code is" in text for text in chat_client.fake_llm.seen)

    login(chat_client, MEHTA)  # same question from the owner: not served from Shah's cache
    mine = ask(chat_client, chat_client.post("/api/threads", json={}).json()["id"], q)
    assert dict(mine)["done"]["cache_hit"] is False


# ---- Phase 8: projects (ADR-025) ---------------------------------------------------------


@pytest.fixture
def mehta_project(db_client) -> dict:
    login(db_client, MEHTA)
    project = db_client.post("/api/projects", json={"name": "Vault audit"}).json()
    r = upload(
        db_client,
        make_pdf("ZEBRA-COMET-3310 project vault notes"),
        "vault.pdf",
        path=f"/api/projects/{project['id']}/documents",
    )
    project["doc"] = r.json()["id"]
    project["thread"] = db_client.post("/api/threads", json={"project_id": project["id"]}).json()
    return project


def test_other_faculty_cannot_touch_my_project(db_client, mehta_project):
    pid, doc = mehta_project["id"], mehta_project["doc"]
    login(db_client, SHAH)
    assert db_client.get("/api/projects").json() == []
    assert db_client.get(f"/api/projects/{pid}/documents").status_code == 404
    assert db_client.patch(f"/api/projects/{pid}", json={"name": "mine"}).status_code == 404
    assert db_client.delete(f"/api/projects/{pid}/documents/{doc}").status_code == 404
    assert (
        upload(db_client, make_pdf("x"), path=f"/api/projects/{pid}/documents").status_code == 404
    )
    assert db_client.post("/api/threads", json={"project_id": pid}).status_code == 404
    assert db_client.get(f"/api/threads?project_id={pid}").json() == []
    assert db_client.get(f"/api/documents/{doc}").status_code == 404
    assert db_client.delete(f"/api/projects/{pid}").status_code == 404

    # Shah's own project cannot reach into Mehta's documents either
    shah_pid = db_client.post("/api/projects", json={"name": "Shah"}).json()["id"]
    assert db_client.delete(f"/api/projects/{shah_pid}/documents/{doc}").status_code == 404

    login(db_client, MEHTA)  # everything is still there for the owner
    assert db_client.get("/api/projects").json()[0]["name"] == "Vault audit"
    assert [d["id"] for d in db_client.get(f"/api/projects/{pid}/documents").json()] == [doc]


def test_admin_cannot_read_project_or_private_documents(db_client, mehta_project, mehta_doc):
    pid, doc = mehta_project["id"], mehta_project["doc"]
    login(db_client, ADMIN)
    assert db_client.get("/api/projects").status_code == 403
    assert db_client.get(f"/api/projects/{pid}/documents").status_code == 403
    assert db_client.get("/api/admin/documents").json() == []
    assert db_client.delete(f"/api/admin/documents/{doc}").status_code == 404
    assert db_client.delete(f"/api/admin/documents/{mehta_doc}").status_code == 404
    stats = db_client.get("/api/admin/stats").text
    assert "vault.pdf" not in stats and "minutes.pdf" not in stats and "Vault audit" not in stats


def test_project_files_only_reach_chats_inside_that_project(chat_client, corpus):
    """A project's file is retrieved only in that project's chats: not in the owner's other
    chats, not in another project of theirs, and never for another user."""
    from conftest import ask, retrieve, run_worker

    login(chat_client, MEHTA)
    pid = chat_client.post("/api/projects", json={"name": "Vault audit"}).json()["id"]
    other_pid = chat_client.post("/api/projects", json={"name": "Other"}).json()["id"]
    pdf = make_pdf("The project vault combination is ZEBRA-COMET-3310 for the strongroom.")
    upload(chat_client, pdf, "vault.pdf", path=f"/api/projects/{pid}/documents")
    run_worker(chat_client.app.state.settings)
    q = "What is the project vault combination ZEBRA-COMET-3310 for the strongroom?"

    inside = retrieve(chat_client, corpus["mehta"], q, project_id=pid)
    assert any("ZEBRA-COMET-3310" in p.context for p in inside)
    for user, project in [
        (corpus["mehta"], None),
        (corpus["mehta"], other_pid),
        (corpus["shah"], None),
        (corpus["shah"], pid),  # even if a forged project id reached the retriever
        (corpus["admin"], None),
    ]:
        passages = retrieve(chat_client, user, q, project_id=project)
        assert all("ZEBRA-COMET-3310" not in p.context for p in passages), (user["email"], project)

    llm = chat_client.fake_llm
    for who, body in [(MEHTA, {}), (MEHTA, {"project_id": other_pid}), (SHAH, {})]:
        login(chat_client, who)
        llm.seen.clear()
        tid = chat_client.post("/api/threads", json=body).json()["id"]
        events = ask(chat_client, tid, q)
        assert not any("combination is ZEBRA" in s for s in llm.seen), (who, body)
        assert all(s.get("title") != "vault.pdf" for e, d in events if e == "sources" for s in d)
