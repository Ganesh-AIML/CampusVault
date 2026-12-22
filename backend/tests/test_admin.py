"""Admin user management and aggregate stats (API.md Admin)."""

import pytest
from conftest import ADMIN, MEHTA, SHAH, ask, login

from app.core.security import COOKIE_NAME

pytestmark = pytest.mark.db


USERS = "/api/admin/users"


def test_admin_routes_are_admin_only(db_client):
    login(db_client, MEHTA)
    assert db_client.get(USERS).status_code == 403
    assert db_client.post(USERS, json={"email": "a@b.co", "name": "A"}).status_code == 403
    assert db_client.get("/api/admin/stats").status_code == 403
    db_client.post("/api/auth/logout")
    db_client.cookies.clear()
    assert db_client.get(USERS).status_code == 401


def test_list_and_create_users(db_client):
    login(db_client, ADMIN)
    users = db_client.get(USERS).json()
    assert len(users) == 4
    assert set(users[0]) == {"id", "email", "name", "role", "disabled", "created_at"}
    assert all(u["disabled"] is False for u in users)

    r = db_client.post(
        "/api/admin/users", json={"email": " New.Prof@TCET.example ", "name": "Dr X"}
    )
    assert r.status_code == 201, r.text
    new = r.json()
    assert new["email"] == "new.prof@tcet.example" and new["role"] == "faculty"
    assert new["disabled"] is False and len(new["temp_password"]) >= 12
    assert len(db_client.get(USERS).json()) == 5

    dup = db_client.post(USERS, json={"email": "new.prof@tcet.example", "name": "Y"})
    assert dup.status_code == 409
    assert db_client.post(USERS, json={"email": "nope", "name": "Y"}).status_code == 422
    assert db_client.post(USERS, json={"email": "a@b.co", "name": " "}).status_code == 422

    me = login(db_client, "new.prof@tcet.example", new["temp_password"])
    assert me.status_code == 200 and me.json()["role"] == "faculty"
    assert db_client.get("/api/documents").status_code == 200  # a working faculty account


def test_disable_blocks_login_and_existing_sessions(db_client):
    login(db_client, SHAH)
    shah_token = db_client.cookies.get(COOKIE_NAME)
    shah_id = db_client.get("/api/auth/me").json()["id"]

    login(db_client, ADMIN)
    r = db_client.patch(f"{USERS}/{shah_id}", json={"disabled": True})
    assert r.status_code == 200 and r.json()["disabled"] is True
    assert "temp_password" not in r.json()

    bad = login(db_client, SHAH)
    wrong = login(db_client, SHAH, "not-the-password")
    assert bad.status_code == wrong.status_code == 401
    assert bad.json() == wrong.json()  # same generic error: no account-state signal

    db_client.cookies.clear()
    db_client.cookies.set(COOKIE_NAME, shah_token)
    assert db_client.get("/api/auth/me").status_code == 401  # old session is dead at once

    db_client.cookies.clear()
    login(db_client, ADMIN)
    assert db_client.patch(f"{USERS}/{shah_id}", json={"disabled": False}).status_code == 200
    assert login(db_client, SHAH).status_code == 200


def test_admin_cannot_disable_self_and_unknown_user_is_404(db_client):
    me = login(db_client, ADMIN).json()
    r = db_client.patch(f"{USERS}/{me['id']}", json={"disabled": True})
    assert r.status_code == 422
    assert login(db_client, ADMIN).status_code == 200
    missing = "00000000-0000-0000-0000-000000000000"
    assert db_client.patch(f"{USERS}/{missing}", json={"disabled": True}).status_code == 404


def test_reset_password(db_client):
    mehta_id = login(db_client, MEHTA).json()["id"]
    login(db_client, ADMIN)
    r = db_client.patch(f"{USERS}/{mehta_id}", json={"reset_password": True})
    assert r.status_code == 200
    temp = r.json()["temp_password"]
    assert login(db_client, MEHTA).status_code == 401  # the old password no longer works
    assert login(db_client, MEHTA, temp).status_code == 200


def test_stats_are_aggregate_counts_only(chat_client, corpus):
    login(chat_client, MEHTA)
    pid = chat_client.post("/api/projects", json={"name": "P"}).json()["id"]
    from conftest import make_pdf, upload

    upload(chat_client, make_pdf("project file"), "p.pdf", path=f"/api/projects/{pid}/documents")
    tid = chat_client.post("/api/threads", json={}).json()["id"]
    ask(chat_client, tid, "Can the Principal condone attendance on medical grounds?")
    ask(chat_client, tid, "Can the Principal condone attendance on medical grounds?")

    login(chat_client, ADMIN)
    r = chat_client.get("/api/admin/stats")
    assert r.status_code == 200
    s = r.json()
    assert s["users"] == {"faculty": 3, "disabled": 0}
    docs = s["documents"]
    assert (docs["global"], docs["private"], docs["project"]) == (1, 2, 1)
    assert docs["by_status"] == {"ready": 3, "queued": 1}
    q = s["queries"]
    assert q["last_7_days"] == 2 and q["by_route"] == {"kb": 1, "cache": 1}
    assert q["cache_hit_rate"] == 0.5 and q["p50_latency_ms"] >= 0
    text = r.text
    for private in ("minutes.pdf", "projects.pdf", "p.pdf", "condone", "MANGO"):
        assert private not in text
