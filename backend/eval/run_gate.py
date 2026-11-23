"""Calibrate and evaluate the answerability gate (ADR-006) on the golden set.

For every golden item the live retriever (ADR-023 configuration) runs as the asking user; the
gate features of its top 5 are labelled answerable (60 items) or not (12 unanswerable + 8
isolation probes, which must look unanswerable to the asker). Two rules are compared with
leave-one-out cross-validation, so every reported number is on an item the rule did not see:
  threshold  best single cut on top1, chosen by Youden's J (recall - false-answer rate)
  logreg     scikit-learn logistic regression on all features (balanced class weights)
The chosen rule is then refitted on all items and written to app/retrieval/gate.json.

Metrics ("positive" = answerable):
  precision           of the questions let through, share that were answerable
  recall              share of answerable questions let through
  false_refusal_rate  share of answerable questions refused (1 - recall)
  false_answer_rate   share of unanswerable questions let through (the LLM would then guess)

Usage, from backend/ (stack up, corpus ingested):
    uv run python -m eval.run_gate            # evaluate both, save the better one
    uv run python -m eval.run_gate --no-save
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import UTC, datetime
from typing import Any

import numpy as np

from app.retrieval.gate import FEATURES, GATE_FILE, Gate, features
from eval.run_retrieval import REPORTS, load_golden


async def collect(device: str) -> tuple[np.ndarray, np.ndarray, list[str]]:
    from sqlalchemy import select

    from app.api.deps import AuthUser
    from app.core.config import get_settings
    from app.db.models import User
    from app.db.session import create_engine, create_sessionmaker
    from app.ml import registry
    from app.retrieval.retriever import Bm25Cache, RetrievalConfig, Retriever
    from app.retrieval.stores.chroma_store import ChromaStore
    from scripts.seed_users import SEED_USERS

    settings = get_settings()
    dev = registry.resolve_device(device)
    engine = create_engine(settings)
    retriever = Retriever(
        ChromaStore(settings.chroma_url, settings.chroma_database),
        Bm25Cache(settings.bm25_dir),
        lambda q: registry.embed([q], settings.embedding_model, dev)[0],
        lambda q, t: registry.rerank_scores(q, t, settings.reranker_model, dev),
    )
    xs, ys, ids = [], [], []
    try:
        async with create_sessionmaker(engine)() as db:
            users = {}
            for su in SEED_USERS:
                u = await db.scalar(select(User).where(User.email == su.email))
                users[su.corpus_owner or "admin"] = AuthUser(u.id, u.email, u.name, u.role)
            for item in load_golden():
                passages = await retriever.retrieve(
                    db, users[item["user"]], item["question"], RetrievalConfig()
                )
                f = features(passages)
                xs.append([f[k] for k in FEATURES])
                ys.append(1 if item["answerable"] else 0)
                ids.append(item["id"])
    finally:
        await engine.dispose()
    return np.array(xs), np.array(ys), ids


def best_threshold(scores: np.ndarray, y: np.ndarray) -> float:
    candidates = np.unique(scores)
    best, best_j = 0.5, -1.0
    for t in candidates:
        pred = scores >= t
        tpr = (pred & (y == 1)).sum() / max((y == 1).sum(), 1)
        fpr = (pred & (y == 0)).sum() / max((y == 0).sum(), 1)
        if tpr - fpr > best_j:
            best, best_j = float(t), tpr - fpr
    return best


def fit_logreg(x: np.ndarray, y: np.ndarray) -> Any:
    from sklearn.linear_model import LogisticRegression

    return LogisticRegression(class_weight="balanced", max_iter=1000).fit(x, y)


def loo_predictions(x: np.ndarray, y: np.ndarray, kind: str) -> np.ndarray:
    preds = np.zeros(len(y), dtype=bool)
    for i in range(len(y)):
        mask = np.arange(len(y)) != i
        if kind == "threshold":
            t = best_threshold(x[mask, 0], y[mask])
            preds[i] = x[i, 0] >= t
        else:
            preds[i] = fit_logreg(x[mask], y[mask]).predict_proba(x[i : i + 1])[0, 1] >= 0.5
    return preds


def metrics(pred: np.ndarray, y: np.ndarray) -> dict[str, float]:
    tp = int((pred & (y == 1)).sum())
    fp = int((pred & (y == 0)).sum())
    pos, neg = int((y == 1).sum()), int((y == 0).sum())
    return {
        "precision": round(tp / max(tp + fp, 1), 3),
        "recall": round(tp / max(pos, 1), 3),
        "false_refusal_rate": round((pos - tp) / max(pos, 1), 3),
        "false_answer_rate": round(fp / max(neg, 1), 3),
        "answerable": pos,
        "unanswerable": neg,
    }


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--device", default="cuda")
    p.add_argument("--no-save", action="store_true")
    args = p.parse_args()

    x, y, ids = asyncio.run(collect(args.device))
    results = {kind: metrics(loo_predictions(x, y, kind), y) for kind in ("threshold", "logreg")}
    # prefer fewer false answers + false refusals combined; ties -> the simpler threshold
    chosen = min(
        results,
        key=lambda k: (
            results[k]["false_refusal_rate"] + results[k]["false_answer_rate"],
            k != "threshold",
        ),
    )
    date = datetime.now(UTC).strftime("%Y-%m-%d")
    provenance = f"golden.jsonl, {len(y)} items, {date}"
    if chosen == "threshold":
        gate = Gate("threshold", best_threshold(x[:, 0], y), "top1", fitted_on=provenance)
    else:
        m = fit_logreg(x, y)
        gate = Gate(
            "logreg",
            0.5,
            coef=[round(float(c), 4) for c in m.coef_[0]],
            intercept=round(float(m.intercept_[0]), 4),
            fitted_on=provenance,
        )
    report = {
        "date": date,
        "features": FEATURES,
        "leave_one_out": results,
        "chosen": chosen,
        "gate": json.loads(gate.to_json()),
        "items": [
            {"id": i, "answerable": int(lbl), **dict(zip(FEATURES, map(float, row), strict=True))}
            for i, lbl, row in zip(ids, y, x, strict=True)
        ],
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    out = REPORTS / f"gate_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for kind, r in results.items():
        print(f"{kind:9} LOO: {r}")
    print(f"chosen: {chosen} -> {gate}")
    if not args.no_save:
        GATE_FILE.write_text(gate.to_json() + "\n", encoding="utf-8")
        print(f"saved {GATE_FILE}")
    print(f"report: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
