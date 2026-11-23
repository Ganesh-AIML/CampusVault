"""Reciprocal Rank Fusion (ADR-005).

score(chunk) = sum over rankings of 1 / (k + rank), rank starting at 1. Only ranks are used, so
BM25 scores (unbounded) and cosine similarities (-1..1) never need to be put on one scale.
k = 60 is the value from the original paper (Cormack et al., 2009); it flattens the difference
between rank 1 and rank 2 so that agreement between rankings matters more than one top spot.
"""

from __future__ import annotations

from collections.abc import Sequence


def rrf(rankings: Sequence[Sequence[str]], k: int = 60) -> list[tuple[str, float]]:
    scores: dict[str, float] = {}
    for ranking in rankings:
        seen: set[str] = set()
        for rank, item in enumerate(ranking, start=1):
            if item in seen:
                continue
            seen.add(item)
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    # stable: ties keep first-seen order
    order = {item: i for i, item in enumerate(scores)}
    return sorted(scores.items(), key=lambda kv: (-kv[1], order[kv[0]]))
