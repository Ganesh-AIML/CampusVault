"""Retrieval: RRF maths (unit) and the hybrid retriever over real Postgres + Chroma + BM25."""

import uuid

import pytest
from conftest import MEHTA, chroma_store, login, retrieve

from app.retrieval.fusion import rrf
from app.retrieval.retriever import RetrievalConfig


def test_rrf_rewards_agreement_and_ignores_scales():
    fused = dict(rrf([["a", "b", "c"], ["b", "d"]], k=60))
    assert fused["b"] == pytest.approx(1 / 62 + 1 / 61)
    assert max(fused, key=fused.get) == "b"  # in both lists beats first in one
    assert fused["a"] == pytest.approx(1 / 61)


def test_rrf_ties_keep_first_seen_order_and_dedupes():
    assert [i for i, _ in rrf([["x", "y"], ["y", "x"]])] == ["x", "y"]
    assert dict(rrf([["a", "a", "b"]]))["a"] == pytest.approx(1 / 61)


@pytest.mark.db
def test_hybrid_finds_the_right_section_with_parent_text(db_client, corpus):
    passages = retrieve(db_client, corpus["mehta"], "condonation on medical grounds")
    top = passages[0]
    assert top.heading.endswith("1.2 Condonation")
    assert "10%" in top.context and top.section_text is not None
    assert top.rerank_score is not None and top.filename.endswith(".pdf")
    # one passage per section after parent expansion
    assert len({p.section_id for p in passages}) == len(passages)


@pytest.mark.db
def test_keyword_only_match_comes_from_bm25(db_client, corpus):
    cfg = RetrievalConfig(dense=False, rerank=False)
    passages = retrieve(db_client, corpus["mehta"], "MANGO-LANTERN-4821", cfg)
    assert passages and "MANGO-LANTERN-4821" in passages[0].text  # text fetched for BM25 ids
    assert passages[0].sources == ["bm25:private"]


@pytest.mark.db
def test_user_sees_global_and_own_private_only(db_client, corpus):
    shah_view = retrieve(db_client, corpus["shah"], "strongroom access code MANGO-LANTERN-4821")
    assert all("MANGO-LANTERN-4821" not in p.context for p in shah_view)
    assert {p.scope for p in shah_view} <= {"global", "private"}
    assert all(
        p.scope == "global" or "KESTREL" in p.context or p.filename == "projects.pdf"
        for p in shah_view
    )

    admin_view = retrieve(db_client, corpus["admin"], "strongroom access code Marathi speech")
    assert admin_view and all(p.scope == "global" for p in admin_view)

    mehta_view = retrieve(db_client, corpus["mehta"], "strongroom access code")
    assert any("MANGO-LANTERN-4821" in p.context for p in mehta_view)


@pytest.mark.db
def test_deleted_document_is_ignored_before_purge(db_client, corpus):
    login(db_client, MEHTA)
    assert db_client.delete(f"/api/documents/{corpus['mehta_doc']}").status_code == 204
    # purge job not run yet: chunks are still in Chroma and BM25
    assert chroma_store(db_client.app.state.settings).count(
        f"kb_user_{uuid.UUID(corpus['mehta']['id']).hex}"
    )
    passages = retrieve(db_client, corpus["mehta"], "strongroom access code MANGO-LANTERN-4821")
    assert all("MANGO-LANTERN-4821" not in p.context for p in passages)


@pytest.mark.db
def test_empty_query_and_no_methods(db_client, corpus):
    assert retrieve(db_client, corpus["mehta"], "   ") == []
    assert (
        retrieve(db_client, corpus["mehta"], "x", RetrievalConfig(dense=False, sparse=False)) == []
    )
