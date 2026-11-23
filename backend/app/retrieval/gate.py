"""Answerability gate (ADR-006): decide from the reranked passages, without an LLM call, whether
the knowledge bases can answer the question. If not, the app refuses (or, from Phase 6, offers a
web search) instead of letting the LLM guess.

Features (all from the reranker's 0..1 relevance scores and the retrieval sources):
  top1       best passage score
  gap        top1 minus the second score (a clear winner vs. several weak matches)
  mean3      mean of the top 3 scores
  agree      1 if the best passage was found by both dense and BM25 search

The decision rule is fitted by eval/run_gate.py on the golden set and saved to gate.json next to
this file: either a threshold on one feature or a logistic regression over all four.
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

FEATURES = ("top1", "gap", "mean3", "agree")
GATE_FILE = Path(__file__).with_name("gate.json")


def features(passages: Sequence[Any]) -> dict[str, float]:
    scores = sorted((p.rerank_score or 0.0 for p in passages), reverse=True)
    if not scores:
        return dict.fromkeys(FEATURES, 0.0)
    top = (
        passages[0]
        if passages[0].rerank_score == scores[0]
        else max(passages, key=lambda p: p.rerank_score or 0.0)
    )
    methods = {s.split(":", 1)[0] for s in top.sources}
    return {
        "top1": scores[0],
        "gap": scores[0] - (scores[1] if len(scores) > 1 else 0.0),
        "mean3": sum(scores[:3]) / len(scores[:3]),
        "agree": 1.0 if {"dense", "bm25"} <= methods else 0.0,
    }


@dataclass(frozen=True)
class Gate:
    kind: str  # "threshold" | "logreg"
    threshold: float
    feature: str = "top1"
    coef: list[float] = field(default_factory=list)
    intercept: float = 0.0
    fitted_on: str = ""  # provenance, e.g. "golden.jsonl, 80 items, 2026-11-23"

    def score(self, feats: dict[str, float]) -> float:
        if self.kind == "logreg":
            z = self.intercept + sum(c * feats[f] for c, f in zip(self.coef, FEATURES, strict=True))
            return 1.0 / (1.0 + math.exp(-z))
        return feats[self.feature]

    def answerable(self, feats: dict[str, float]) -> bool:
        return self.score(feats) >= self.threshold

    def to_json(self) -> str:
        return json.dumps(self.__dict__, indent=2)

    @classmethod
    def load(cls, path: Path = GATE_FILE) -> Gate:
        if not path.exists():
            # Uncalibrated fallback, used only until eval/run_gate.py has written gate.json.
            return cls(kind="threshold", threshold=0.5, fitted_on="default (not calibrated)")
        return cls(**json.loads(path.read_text(encoding="utf-8")))
