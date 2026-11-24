"""Evaluate the embedding router (ADR-007) on held-out utterances (eval/datasets/router.jsonl:
none of them is a router example). Reports accuracy, per-route precision/recall and the
confusion matrix; "question" misrouted to small talk is the costly error (no retrieval).
Also routes the 80 golden-set questions, which should all stay on the question path.

Usage, from backend/:   uv run python -m eval.run_router [--margin 0.05]
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from app.agent import router as router_mod
from app.agent.router import EmbeddingRouter

DATA = Path(__file__).parent / "datasets" / "router.jsonl"
GOLDEN = Path(__file__).parent / "datasets" / "golden.jsonl"
REPORTS = Path(__file__).parent / "reports"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--device", default="cuda")
    p.add_argument("--margin", type=float, default=router_mod.MARGIN)
    args = p.parse_args()

    from app.core.config import get_settings
    from app.ml import registry

    settings = get_settings()
    device = registry.resolve_device(args.device)
    router_mod.MARGIN = args.margin
    r = EmbeddingRouter(lambda texts: registry.embed(texts, settings.embedding_model, device))
    items = [json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines() if line]
    pairs = [(it["route"], r.route(it["text"])) for it in items]
    labels = sorted({g for g, _ in pairs} | {p_ for _, p_ in pairs})
    confusion = Counter(pairs)
    per_route = {}
    for lab in labels:
        tp = confusion[(lab, lab)]
        pred = sum(c for (g, p_), c in confusion.items() if p_ == lab)
        gold = sum(c for (g, p_), c in confusion.items() if g == lab)
        per_route[lab] = {
            "precision": round(tp / pred, 3) if pred else None,
            "recall": round(tp / gold, 3) if gold else None,
            "n": gold,
        }
    accuracy = round(sum(c for (g, p_), c in confusion.items() if g == p_) / len(pairs), 3)
    # every golden-set item is a question (follow-ups as written): none should leave that path
    golden = [json.loads(line) for line in GOLDEN.read_text(encoding="utf-8").splitlines() if line]
    golden_pred = [r.route(g["question"]) for g in golden]
    golden_routes = Counter(golden_pred)
    golden_off = [
        {"id": g["id"], "pred": p_}
        for g, p_ in zip(golden, golden_pred, strict=True)
        if p_ != "question"
    ]
    report = {
        "date": datetime.now(UTC).strftime("%Y-%m-%d"),
        "margin": args.margin,
        "items": len(pairs),
        "accuracy": accuracy,
        "golden_questions": {
            "n": len(golden),
            "routed_question": golden_routes["question"],
            "share": round(golden_routes["question"] / len(golden), 3),
            "off_route": golden_off,
        },
        "per_route": per_route,
        "confusion": {f"{g}->{p_}": c for (g, p_), c in sorted(confusion.items())},
        "errors": [
            {"text": it["text"], "gold": g, "pred": p_}
            for it, (g, p_) in zip(items, pairs, strict=True)
            if g != p_
        ],
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    out = REPORTS / f"router_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                k: report[k]
                for k in ("margin", "accuracy", "per_route", "errors", "golden_questions")
            },
            indent=2,
        )
    )
    print(f"report: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
