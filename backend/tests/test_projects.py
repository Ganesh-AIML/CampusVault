"""Projects (ADR-025): CRUD, project files in their own scope, project chats, deletion, and the
per-message effort level."""

import re
import uuid

import pytest
from conftest import (
    MEHTA,
    answer_text,
    ask,
    chroma_store,
    login,
    make_pdf,
    render_sample,
    retrieve,
    run_worker,
    upload,
)

from app.agent import prompts
from app.retrieval.stores.bm25_store import Bm25Index
from app.retrieval.stores.chroma_store import collection_name

pytestmark = pytest.mark.db

PROJECT_SECRET = "\n## 3. Lab grant\nThe ZEBRA-COMET-3310 lab grant pays for GPU time.\n"


def new_project(client, name: str = "NAAC criterion 3") -> dict:
    r = client.post("/api/projects", json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()


def project_upload(client, pid: str, data: bytes, name: str = "grant.pdf"):
    return upload(client, data, name, path=f"/api/projects/{pid}/documents")


@pytest.fixture
def mehta_project(chat_client, corpus, tmp_path, monkeypatch) -> dict:
    """Mehta's project holding one ingested file with a phrase found nowhere else."""
    login(chat_client, MEHTA)
    project = new_project(chat_client)
    pdf = render_sample(tmp_path / "p", monkeypatch, "pdf", extra=PROJECT_SECRET).read_bytes()
    r = project_upload(chat_client, project["id"], pdf)
    assert r.status_code == 202, r.text
    run_worker(chat_client.app.state.settings)
    project["doc"] = r.json()["id"]
    return project


def test_project_crud(db_client):
    login(db_client, MEHTA)
    assert db_client.get("/api/projects").json() == []
    a = new_project(db_client, "  Course AI-301  ")
    assert a["name"] == "Course AI-301" and set(a) == {"id", "name", "created_at", "updated_at"}
    b = new_project(db_client, "Research proposal")
    assert [p["id"] for p in db_client.get("/api/projects").json()] == [b["id"], a["id"]]

    r = db_client.patch(f"/api/projects/{a['id']}", json={"name": "Course AI-302"})
    assert r.status_code == 200 and r.json()["name"] == "Course AI-302"
    assert db_client.get("/api/projects").json()[0]["id"] == a["id"]  # renamed: newest first

    for bad in ("", "   ", "x" * 101):
        assert db_client.post("/api/projects", json={"name": bad}).status_code == 422
    assert db_client.patch(f"/api/projects/{uuid.uuid4()}", json={"name": "x"}).status_code == 404

    assert db_client.delete(f"/api/projects/{b['id']}").status_code == 204
    assert [p["id"] for p in db_client.get("/api/projects").json()] == [a["id"]]
    assert db_client.delete(f"/api/projects/{b['id']}").status_code == 404


def test_project_documents_live_in_their_own_scope(db_client):
    me = login(db_client, MEHTA).json()
    pid = new_project(db_client)["id"]
    pdf = make_pdf("Project notes on the lab grant ZEBRA-COMET-3310")
    r = project_upload(db_client, pid, pdf)
    assert r.status_code == 202 and r.json()["status"] == "queued"
    doc_id = r.json()["id"]

    listed = db_client.get(f"/api/projects/{pid}/documents").json()
    assert [d["id"] for d in listed] == [doc_id] and listed[0]["scope"] == "project"
    assert db_client.get("/api/documents").json() == []  # not in the private KB list
    assert db_client.get(f"/api/documents/{doc_id}").status_code == 404
    assert project_upload(db_client, pid, pdf).status_code == 409  # same file, same project
    assert upload(db_client, pdf).status_code == 202  # same file in the private KB is fine
    assert project_upload(db_client, pid, b"not a pdf", "x.pdf").status_code == 415

    settings = db_client.app.state.settings
    run_worker(settings)
    assert db_client.get(f"/api/projects/{pid}/documents").json()[0]["status"] == "ready"
    store = chroma_store(settings)
    project_col = collection_name(uuid.UUID(me["id"]), uuid.UUID(pid))
    assert project_col == f"kb_project_{uuid.UUID(pid).hex}"
    _, texts = store.all_chunks(project_col)
    assert any("ZEBRA-COMET-3310" in t for t in texts)
    assert Bm25Index.load(settings.bm25_dir, project_col) is not None
    files = [p for p in settings.upload_dir.rglob("*") if p.is_file()]
    assert any(p.parent == settings.upload_dir / "projects" / pid for p in files)

    assert db_client.delete(f"/api/projects/{pid}/documents/{doc_id}").status_code == 204
    assert db_client.get(f"/api/projects/{pid}/documents").json() == []
    run_worker(settings)
    assert store.all_chunks(project_col) == ([], [])
    assert Bm25Index.load(settings.bm25_dir, project_col) is None


def test_threads_carry_their_project(db_client):
    login(db_client, MEHTA)
    pid = new_project(db_client)["id"]
    plain = db_client.post("/api/threads", json={}).json()
    inside = db_client.post("/api/threads", json={"project_id": pid}).json()
    assert plain["project_id"] is None and inside["project_id"] == pid
    assert len(db_client.get("/api/threads").json()) == 2
    assert [t["id"] for t in db_client.get(f"/api/threads?project_id={pid}").json()] == [
        inside["id"]
    ]
    r = db_client.post("/api/threads", json={"project_id": str(uuid.uuid4())})
    assert r.status_code == 404


def test_project_chat_reads_project_files_and_outside_does_not(chat_client, mehta_project):
    pid = mehta_project["id"]
    mehta = login(chat_client, MEHTA).json()
    q = "Who pays for the ZEBRA-COMET-3310 lab grant GPU time?"

    passages = retrieve(chat_client, mehta, q, project_id=pid)
    assert any(p.scope == "project" and "ZEBRA-COMET-3310" in p.context for p in passages)
    assert all("ZEBRA-COMET-3310" not in p.context for p in retrieve(chat_client, mehta, q))

    chat_client.fake_llm.seen.clear()
    tid = chat_client.post("/api/threads", json={"project_id": pid}).json()["id"]
    ask(chat_client, tid, q)
    assert any(
        "This project's KB" in s and "ZEBRA-COMET-3310 lab grant" in s
        for s in chat_client.fake_llm.seen
    )

    chat_client.fake_llm.seen.clear()
    outside = chat_client.post("/api/threads", json={}).json()["id"]
    events = ask(chat_client, outside, q)
    assert dict(events)["done"]["cache_hit"] is False  # different scopes, different cache key
    assert not any("lab grant pays" in s for s in chat_client.fake_llm.seen)
    assert all(s["kb"] != "project" for e, d in events if e == "sources" for s in d)


def test_list_documents_tool_shows_project_files_only_inside(chat_client, mehta_project):
    login(chat_client, MEHTA)
    tid = chat_client.post("/api/threads", json={"project_id": mehta_project["id"]}).json()["id"]
    assert "grant.pdf" in answer_text(ask(chat_client, tid, "Which documents do I have?"))
    outside = chat_client.post("/api/threads", json={}).json()["id"]
    assert "grant.pdf" not in answer_text(ask(chat_client, outside, "Which documents do I have?"))


def test_delete_project_removes_threads_files_and_indexes(chat_client, mehta_project):
    pid = mehta_project["id"]
    me = login(chat_client, MEHTA).json()
    settings = chat_client.app.state.settings
    tid = chat_client.post("/api/threads", json={"project_id": pid}).json()["id"]
    ask(chat_client, tid, "Hello there!")
    keep = chat_client.post("/api/threads", json={}).json()["id"]

    assert chat_client.delete(f"/api/projects/{pid}").status_code == 204
    assert chat_client.get(f"/api/threads/{tid}/messages").status_code == 404
    assert [t["id"] for t in chat_client.get("/api/threads").json()] == [keep]
    assert chat_client.get(f"/api/projects/{pid}/documents").status_code == 404
    assert not (settings.upload_dir / "projects" / pid).exists()
    run_worker(settings)
    col = collection_name(uuid.UUID(me["id"]), uuid.UUID(pid))
    assert chroma_store(settings).all_chunks(col) == ([], [])
    assert Bm25Index.load(settings.bm25_dir, col) is None
    # a retrieval that still named the project finds nothing from it
    q = "ZEBRA-COMET-3310 lab grant"
    assert all(p.scope != "project" for p in retrieve(chat_client, me, q, project_id=pid))


PASSAGE = re.compile(r"^\[\d+\] \(", re.M)


def answer_prompt(llm) -> tuple[str, str]:
    """(system, user) of the last answering call."""
    i = max(i for i, s in enumerate(llm.calls) if s.startswith(prompts.ANSWER_SYSTEM))
    return llm.calls[i], llm.seen[i]


def test_effort_sets_passages_prompt_and_cache_key(chat_client, corpus):
    login(chat_client, MEHTA)
    tid = chat_client.post("/api/threads", json={}).json()["id"]
    q = "Can the Principal condone attendance on medical grounds?"
    llm = chat_client.fake_llm

    counts = {}
    for effort in ("low", "medium", "high"):
        events = ask(chat_client, tid, q, effort=effort)
        assert dict(events)["done"]["cache_hit"] is False  # effort is part of the cache key
        system, user = answer_prompt(llm)
        counts[effort] = len(PASSAGE.findall(user))
        assert system.endswith(prompts.EFFORT_STYLE[effort])
    assert counts["low"] == 3 and counts["medium"] == 5 and counts["high"] > 5, counts

    assert dict(ask(chat_client, tid, q, effort="low"))["done"]["cache_hit"] is True
    assert dict(ask(chat_client, tid, q))["done"]["cache_hit"] is True  # default is medium

    r = chat_client.post(f"/api/threads/{tid}/messages", json={"content": q, "effort": "max"})
    assert r.status_code == 422
