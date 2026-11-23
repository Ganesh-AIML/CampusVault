"""Retrieval metrics: hand-computed cases."""

import math

import pytest

from eval.metrics import (
    Target,
    hits_for_chunk,
    mean_scores,
    mrr_at_k,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    score_ranking,
    section_matches,
)

TARGETS = [Target("rules", "4.2", 2), Target("exam", "3", 1)]


def test_section_matching():
    assert section_matches("4.2", "4.2")
    assert section_matches("4.2", "4")
    assert not section_matches("4", "4.2")
    assert not section_matches("14.2", "4")
    assert not section_matches("4.21", "4.2")


def test_hits_for_chunk():
    assert hits_for_chunk("rules", ["4.1", "4.2"], TARGETS) == [0]
    assert hits_for_chunk("exam", ["3.4"], TARGETS) == [1]
    assert hits_for_chunk("rules", ["3"], TARGETS) == []


def test_basic_metrics():
    ranked = [[], [0], [0], [], [1]]
    assert precision_at_k(ranked, 5) == pytest.approx(3 / 5)
    assert recall_at_k(ranked, 2, 2) == pytest.approx(1 / 2)
    assert recall_at_k(ranked, 2, 5) == 1.0
    assert mrr_at_k(ranked, 10) == pytest.approx(1 / 2)
    assert mrr_at_k([[], []], 10) == 0.0


def test_ndcg_counts_each_target_once():
    grades = [2, 1]
    perfect = [[0], [1]]
    assert ndcg_at_k(perfect, grades, 10) == pytest.approx(1.0)
    # the same section ten times must not beat the ideal ranking
    assert ndcg_at_k([[0]] * 10, grades, 10) < 1.0
    ranked = [[], [0]]
    expected = (3 / math.log2(3)) / (3 / math.log2(2) + 1 / math.log2(3))
    assert ndcg_at_k(ranked, grades, 10) == pytest.approx(expected)


def test_score_and_mean():
    s = score_ranking([[0], [1]], TARGETS, k=5, k_rank=10)
    assert s == {"recall@5": 1.0, "precision@5": 0.4, "mrr@10": 1.0, "ndcg@10": 1.0}
    assert mean_scores([{"a": 1.0}, {"a": 0.0}]) == {"a": 0.5}
