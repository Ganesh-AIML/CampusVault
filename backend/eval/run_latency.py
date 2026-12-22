"""Latency p50 / p95 of the live chat path on the golden set (EVALUATION.md, Latency).

Every golden question is asked once on an empty answer cache (fresh thread each), then every
question that got a KB answer is asked again, which is served from the cache. Measured
in-process through eval/live_chat.py (the API's graph without HTTP and the database writes):

  retrieval    hybrid retrieval + rerank + parent expansion (the retrieve node)
  first token  from the start of the turn to the first streamed answer token
  total        whole turn; for the "no answer" path, until the refusal or the web-permission
               prompt (web search is stubbed, so no query leaves the machine)

The first question is a warm-up (model loading) and is not counted.

Usage, from backend/ (stack up, corpus ingested, Ollama running, API stopped to free VRAM):
    uv run python -m eval.run_latency [--top-n 3]
Writes eval/reports/latency_<UTC timestamp>.json and prints Markdown rows.
"""

from __future__ import annotations

import argparse
import json
import platform
from datetime import UTC, datetime
from typing import Any

from eval.live_chat import LiveChat, TurnResult, percentiles, run
from eval.run_retrieval import REPORTS, load_golden


def summarise(cold: list[TurnResult], warm: list[TurnResult]) -> dict[str, Any]:
    answered = [r for r in cold if r.answered_from_kb]
    no_answer = [r for r in cold if not r.answered_from_kb]
    hits = [r for r in warm if r.cache_hit]
    return {
        "kb_answer_retrieval_ms": percentiles([r.retrieval_ms for r in answered if r.retrieval_ms]),
        "kb_answer_first_token_ms": percentiles(
            [r.first_token_ms for r in answered if r.first_token_ms]
        ),
        "kb_answer_total_ms": percentiles([r.total_ms for r in answered]),
        "no_answer_total_ms": percentiles([r.total_ms for r in no_answer]),
        "cache_hit_total_ms": percentiles([r.total_ms for r in hits]),
        # the answer call is the last LLM call of a KB-answered turn
        "kb_answer_prompt_tokens": percentiles(
            [r.llm_calls[-1]["prompt_eval_count"] for r in answered if r.llm_calls]
        ),
        "kb_answer_prompt_eval_ms": percentiles(
            [r.llm_calls[-1]["prompt_eval_duration"] / 1e6 for r in answered if r.llm_calls]
        ),
        "counts": {
            "asked": len(cold),
            "kb_answered": len(answered),
            "no_answer": len(no_answer),
            "web_permission_prompts": sum(r.permission_requested for r in no_answer),
            "repeated": len(warm),
            "cache_hits": len(hits),
        },
    }


async def measure(
    limit: int | None, top_n: int | None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    golden = load_golden()[:limit] if limit else load_golden()
    rows, cold, warm = [], [], []
    async with LiveChat(top_n=top_n) as chat:
        await chat.ask("faculty_mehta", "What is the minimum attendance requirement?")  # warm-up
        await chat.redis.flushdb()
        for n, item in enumerate(golden, 1):
            r = await chat.ask(item["user"], item["question"], item.get("history"))
            cold.append(r)
            rows.append({"id": item["id"], "pass": "cold", **row_of(r)})
            print(f"{n:3}/{len(golden)} {item['id']} {r.route:10} {r.total_ms:8.0f} ms", flush=True)
        for item, first in zip(golden, cold, strict=True):
            if first.answered_from_kb:
                r = await chat.ask(item["user"], item["question"], item.get("history"))
                warm.append(r)
                rows.append({"id": item["id"], "pass": "repeat", **row_of(r)})
        config = {
            "llm": chat.settings.llm_model,
            "ml_device": chat.settings.ml_device,
            "embedder": chat.settings.embedding_model,
            "reranker": chat.settings.reranker_model,
            "top_n": top_n or 5,
        }
    return rows, {"config": config, **summarise(cold, warm)}


def row_of(r: TurnResult) -> dict[str, Any]:
    return {
        "route": r.route,
        "cache_hit": r.cache_hit,
        "permission_requested": r.permission_requested,
        "retrieval_ms": r.retrieval_ms and round(r.retrieval_ms, 1),
        "first_token_ms": r.first_token_ms and round(r.first_token_ms, 1),
        "total_ms": round(r.total_ms, 1),
        "llm_calls": r.llm_calls,
    }


LABELS = {
    "cache_hit_total_ms": "Cache hit, total",
    "kb_answer_retrieval_ms": "KB answer (cache miss): retrieval",
    "kb_answer_first_token_ms": "KB answer (cache miss): first token",
    "kb_answer_total_ms": "KB answer (cache miss): total",
    "no_answer_total_ms": "No KB answer: total to refusal or web-permission prompt",
}


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--limit", type=int, help="only the first N golden items (smoke run)")
    p.add_argument("--top-n", type=int, help="passages given to the LLM (default 5)")
    args = p.parse_args()

    rows, summary = run(measure(args.limit, args.top_n))
    date = datetime.now(UTC).strftime("%Y-%m-%d")
    report = {
        "date": date,
        "machine": platform.platform(),
        **summary,
        "items": rows,
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    out = REPORTS / f"latency_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\ncounts: {summary['counts']}\nreport: {out}\n")
    for key in ("kb_answer_prompt_tokens", "kb_answer_prompt_eval_ms"):
        print(f"{key}: {summary[key]}")
    for key, label in LABELS.items():
        s = summary[key]
        print(f"| {date} | {label} (n={s['n']}) | {s['p50']} | {s['p95']} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
