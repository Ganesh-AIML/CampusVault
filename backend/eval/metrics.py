"""Retrieval metrics over graded relevance.

A golden item lists its relevant *targets*: (doc, section, grade), grade 2 = answers the question,
grade 1 = supporting. A retrieved chunk "hits" a target when it comes from that document and
overlaps that section (or one of its subsections). One ranked result list is therefore a list of
"which targets does chunk i hit", which is all these functions need.

- Precision@k: share of the top k chunks that hit any target.
- Recall@k: share of the targets hit by at least one chunk in the top k.
- MRR@k: 1 / rank of the first chunk that hits any target (0 if none in the top k).
- NDCG@k: graded gain (2^grade - 1) / log2(rank + 1). Each target earns its gain once, at the
  first chunk that hits it, so ten chunks of the same section cannot score above the ideal.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Target:
    doc: str
    section: str
    grade: int


def section_matches(chunk_section: str, target_section: str) -> bool:
    """'4.2' matches target '4.2' and target '4'; '4' does not match target '4.2'."""
    return chunk_section == target_section or chunk_section.startswith(target_section + ".")


def hits_for_chunk(doc: str, sections: Sequence[str], targets: Sequence[Target]) -> list[int]:
    """Indexes of the targets one chunk (from `doc`, spanning `sections`) hits."""
    return [
        i
        for i, t in enumerate(targets)
        if t.doc == doc and any(section_matches(s, t.section) for s in sections)
    ]


def precision_at_k(ranked_hits: Sequence[Sequence[int]], k: int) -> float:
    return sum(1 for h in ranked_hits[:k] if h) / k


def recall_at_k(ranked_hits: Sequence[Sequence[int]], n_targets: int, k: int) -> float:
    if n_targets == 0:
        return 0.0
    found = {i for h in ranked_hits[:k] for i in h}
    return len(found) / n_targets


def mrr_at_k(ranked_hits: Sequence[Sequence[int]], k: int) -> float:
    for rank, h in enumerate(ranked_hits[:k], start=1):
        if h:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(ranked_hits: Sequence[Sequence[int]], grades: Sequence[int], k: int) -> float:
    def gain(g: int) -> float:
        return 2.0**g - 1.0

    seen: set[int] = set()
    dcg = 0.0
    for rank, h in enumerate(ranked_hits[:k], start=1):
        new = [i for i in h if i not in seen]
        seen.update(new)
        if new:
            dcg += max(gain(grades[i]) for i in new) / math.log2(rank + 1)
    ideal = sorted(grades, reverse=True)[:k]
    idcg = sum(gain(g) / math.log2(rank + 1) for rank, g in enumerate(ideal, start=1))
    return dcg / idcg if idcg else 0.0


def score_ranking(
    ranked_hits: Sequence[Sequence[int]], targets: Sequence[Target], k: int = 5, k_rank: int = 10
) -> dict[str, float]:
    grades = [t.grade for t in targets]
    return {
        f"recall@{k}": recall_at_k(ranked_hits, len(targets), k),
        f"precision@{k}": precision_at_k(ranked_hits, k),
        f"mrr@{k_rank}": mrr_at_k(ranked_hits, k_rank),
        f"ndcg@{k_rank}": ndcg_at_k(ranked_hits, grades, k_rank),
    }


def mean_scores(rows: Sequence[dict[str, float]]) -> dict[str, float]:
    if not rows:
        return {}
    return {key: round(sum(r[key] for r in rows) / len(rows), 4) for key in rows[0]}
