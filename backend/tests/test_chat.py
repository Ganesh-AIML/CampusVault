"""Chat (Phase 5): threads, SSE answers with citations, gate refusals, answer cache with KB-version
invalidation, condense for follow-ups, map-reduce summaries. Fake LLM, real stores."""

import asyncio

import pytest
from conftest import (
    ADMIN,
    MEHTA,
    SHAH,
    answer_text,
    ask,
    login,
    make_pdf,
    run_worker,
    upload,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.agent import prompts
from app.agent.graph import SUMMARISE, needs_condense
from app.agent.summarise import split_parts
from app.cache.answer_cache import cache_key, normalise
from app.db.models import QueryLog
from app.retrieval.gate import Gate

# ---- unit ---------------------------------------------------------------------------------


def test_cache_key_is_scoped_and_versioned():
    import uuid

    a, b = uuid.uuid4(), uuid.uuid4()
    k = cache_key(a, "What is ATKT?", {"global": 1}, "qwen3:8b", "p1")
    assert k == cache_key(a, "  what is   ATKT ", {"global": 1}, "qwen3:8b", "p1")
    assert k != cache_key(b, "What is ATKT?", {"global": 1}, "qwen3:8b", "p1")  # per user
    assert k != cache_key(a, "What is ATKT?", {"global": 2}, "qwen3:8b", "p1")  # KB changed
    assert k != cache_key(a, "What is ATKT?", {"global": 1}, "qwen3:8b", "p2")  # prompt changed
    assert "atkt" not in k.lower() and normalise("Hi THERE?!") == "hi there"


def test_summarise_rule_and_parts():
    assert SUMMARISE.match("Summarise the exam circular")
    assert SUMMARISE.match("please summarize my lesson plan")
    assert SUMMARISE.match("Give me a summary of the hostel rules")
    assert not SUMMARISE.match("What does the summary table say?")
    parts = split_parts([("A", "x" * 50), ("B", "y" * 50), ("C", "z" * 250)], limit=120)
    assert len(parts) == 4 and all(len(p) <= 120 for p in parts)
    assert parts[0].startswith("A") and "B" in parts[0] and parts[1].startswith("C")  # order kept


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("And what is the late fee for that?", True),
        ("What about medical cases?", True),
        ("Who approves it?", True),
        ("Why?", True),  # too short to stand alone
        ("What is the minimum attendance to sit for the ESE?", False),
        ("Which students in my UT1 marks sheet need remedial classes?", False),
    ],
)
def test_needs_condense(message, expected):
    assert needs_condense(message) is expected


def test_gate_rules():
    feats = {"top1": 0.8, "gap": 0.5, "mean3": 0.5, "agree": 1.0}
    assert Gate("threshold", 0.5).answerable(feats)
    assert not Gate("threshold", 0.9).answerable(feats)
    lr = Gate("logreg", 0.5, coef=[2.0, 1.0, 1.0, 0.0], intercept=-1.0)
    assert lr.answerable(feats) and not lr.answerable(dict.fromkeys(feats, 0.0))


# ---- API ----------------------------------------------------------------------------------

pytestmark = pytest.mark.db


def new_thread(client) -> str:
    r = client.post("/api/threads", json={})
    assert r.status_code == 201
    return r.json()["id"]


def query_logs(client) -> list[QueryLog]:
    async def read():
        url = client.app.state.settings.database_url.get_secret_value()
        engine = create_async_engine(url, poolclass=NullPool)
        try:
            async with AsyncSession(engine) as db:
                return list(await db.scalars(select(QueryLog).order_by(QueryLog.id)))
        finally:
            await engine.dispose()

    return asyncio.run(read())


def test_answer_streams_with_citation_and_is_saved(chat_client, corpus):
    login(chat_client, MEHTA)
    tid = new_thread(chat_client)
    events = ask(chat_client, tid, "What is the condonation limit on medical grounds?")
    names = [e for e, _ in events]
    assert names[0] == "route" and events[0][1] == {"route": "question"}
    assert names.count("token") > 3  # streamed word by word
    assert names[-2:] == ["sources", "done"]
    assert answer_text(events) == "The Principal may condone up to 10% on medical grounds [1]."
    sources = dict(events)["sources"]
    assert sources[0]["kb"] == "global" and sources[0]["title"] == "rules.pdf"
    assert sources[0]["heading"].endswith("1.2 Condonation")
    done = dict(events)["done"]
    assert done["cache_hit"] is False and done["latency_ms"] >= 0

    msgs = chat_client.get(f"/api/threads/{tid}/messages").json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[1]["sources"] == sources and msgs[1]["route"] == "question"
    thread = chat_client.get("/api/threads").json()[0]
    assert thread["title"].startswith("What is the condonation limit")
    log = query_logs(chat_client)[-1]
    assert log.route == "kb" and log.answerable is True and not log.cache_hit


def test_cache_hit_then_invalidated_by_upload(chat_client, corpus):
    login(chat_client, MEHTA)
    tid = new_thread(chat_client)
    q = "What is the condonation limit on medical grounds?"
    ask(chat_client, tid, q)
    llm_calls = len(chat_client.fake_llm.calls)

    second = ask(chat_client, new_thread(chat_client), q.upper())  # normalised: same key
    assert dict(second)["route"] == {"route": "cache"}
    assert dict(second)["done"]["cache_hit"] is True
    assert answer_text(second).endswith("[1].")
    assert len(chat_client.fake_llm.calls) == llm_calls  # no LLM call on a hit
    assert query_logs(chat_client)[-1].route == "cache"

    upload(chat_client, make_pdf("New private note"), "note.pdf")  # bumps Mehta's KB version
    run_worker(chat_client.app.state.settings)
    third = ask(chat_client, new_thread(chat_client), q)
    assert dict(third)["done"]["cache_hit"] is False


def test_unanswerable_is_refused_and_not_cached(chat_client, corpus):
    login(chat_client, MEHTA)
    tid = new_thread(chat_client)
    q = "What is the canteen menu on Fridays?"
    events = ask(chat_client, tid, q)
    assert answer_text(events) == prompts.REFUSAL
    assert "sources" not in dict(events)
    calls = len(chat_client.fake_llm.calls)
    assert prompts.ANSWER_SYSTEM not in chat_client.fake_llm.calls  # gate refused: no LLM
    again = ask(chat_client, new_thread(chat_client), q)  # new thread: no condense
    assert dict(again)["done"]["cache_hit"] is False and calls <= len(chat_client.fake_llm.calls)
    assert query_logs(chat_client)[-1].route == "refused"


def test_follow_up_is_condensed_using_thread_history(chat_client, corpus):
    login(chat_client, MEHTA)
    tid = new_thread(chat_client)
    ask(chat_client, tid, "Tell me about attendance rules")
    events = ask(chat_client, tid, "And what about medical cases?")
    standalone = ask(chat_client, tid, "Which office issues hall tickets for the examination?")
    assert chat_client.fake_llm.calls.count(prompts.CONDENSE_SYSTEM) == 1  # not for a standalone
    assert "sources" in dict(standalone) or answer_text(standalone) == prompts.REFUSAL
    assert prompts.CONDENSE_SYSTEM in chat_client.fake_llm.calls
    # the condensed question mentions condonation, so retrieval finds section 1.2
    assert "10%" in answer_text(events)


def test_first_message_is_not_condensed(chat_client, corpus):
    login(chat_client, MEHTA)
    ask(chat_client, new_thread(chat_client), "What is the condonation limit?")
    assert prompts.CONDENSE_SYSTEM not in chat_client.fake_llm.calls


def test_summarise_document_map_reduce(chat_client, corpus):
    login(chat_client, MEHTA)
    tid = new_thread(chat_client)
    events = ask(chat_client, tid, "Summarise the rules document")
    assert dict(events)["route"] == {"route": "summarise"}
    assert answer_text(events).count("- Point") == 5
    assert dict(events)["sources"][0]["title"] == "rules.pdf"
    assert query_logs(chat_client)[-1].route == "summarise"

    # a later turn in the same thread still routes by the user's own words
    again = ask(chat_client, tid, "Summarise the rules document please")
    assert dict(again)["route"] == {"route": "summarise"}

    unknown = ask(chat_client, tid, "Summarise the parking policy")
    assert answer_text(unknown).startswith("Which document should I summarise?")
    assert "rules.pdf" in answer_text(unknown) and "projects.pdf" not in answer_text(unknown)


def test_threads_are_private_and_roles_enforced(chat_client, corpus):
    login(chat_client, MEHTA)
    tid = new_thread(chat_client)
    ask(chat_client, tid, "What is the condonation limit on medical grounds?")

    login(chat_client, SHAH)
    assert chat_client.get("/api/threads").json() == []
    assert chat_client.get(f"/api/threads/{tid}/messages").status_code == 404
    r = chat_client.post(f"/api/threads/{tid}/messages", json={"content": "hi"})
    assert r.status_code == 404
    assert chat_client.delete(f"/api/threads/{tid}").status_code == 404

    login(chat_client, ADMIN)
    assert chat_client.get("/api/threads").status_code == 403

    login(chat_client, MEHTA)
    assert chat_client.delete(f"/api/threads/{tid}").status_code == 204
    assert chat_client.get(f"/api/threads/{tid}/messages").status_code == 404


def test_validation(chat_client, corpus):
    login(chat_client, MEHTA)
    tid = new_thread(chat_client)
    assert chat_client.post(f"/api/threads/{tid}/messages", json={"content": ""}).status_code == 422
    big = "x" * 4001
    assert (
        chat_client.post(f"/api/threads/{tid}/messages", json={"content": big}).status_code == 422
    )


def test_years_missing_guard():
    from app.agent.graph import years_missing

    assert years_missing("latest UGC rules in 2026?", ["UGC Regulations, 2009"]) == ["2026"]
    assert years_missing("fees for 2027", ["Fee Structure 2026-27"]) == []
    assert years_missing("ISE-1 dates", ["24 to 29 August 2026"]) == []
