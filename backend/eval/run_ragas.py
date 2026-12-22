"""RAGAS evaluation of generated answers on the synthetic sample corpus (EVALUATION.md, RAGAS).

Two steps, so the slow local generation and the cloud judge can run at different times:

  generate  Ask every answerable golden question through the live chat graph (eval/live_chat.py:
            qwen3 via Ollama, the real retriever and gate, web search stubbed). Saves the answer
            and the exact passages the LLM read to reports/ragas_answers_<UTC stamp>.json.
  judge     Score the answers that came from the knowledge base with four RAGAS 0.4 metrics:
              faithfulness       share of the answer's claims supported by the passages
              answer_relevancy   how well the answer addresses the question (questions
                                 generated back from the answer, compared by embedding)
              context_precision  are the passages that help ranked first (vs the reference)
              context_recall     share of the reference answer's claims found in the passages
            Answers the system refused (gate, LLM or web-permission prompt) are not scored; the
            answer rate is reported next to the scores.

Judges (both through an OpenAI-compatible endpoint):
  gemini  Google Gemini (key: GEMINI_API_KEY in .env, read through app settings, never printed).
          Allowed only because the corpus is synthetic (CLAUDE.md, privacy rules).
  ollama  qwen3:8b locally. Weaker, and grading its own answers, so reported only as a check.
Answer relevancy embeds with BGE-M3 locally, so only judge prompts go to the cloud.

The judge step saves after every item and skips items already scored, so a run stopped by a
free-tier quota can be resumed later with the same command. Roughly 11 judge calls per item
(2 faithfulness, 3 answer relevancy, 1 per passage for context precision, 1 context recall).

Usage, from backend/:
    uv run python -m eval.run_ragas generate [--top-n 3]         # Ollama + stack up
    uv run python -m eval.run_ragas judge --judge gemini --model gemini-2.5-flash [--rpm 8]
    uv run python -m eval.run_ragas judge --judge ollama
    uv run python -m eval.run_ragas list-models --judge gemini   # model ids your key can use
`judge` uses the newest answers file unless --answers is given; scores go to
reports/ragas_scores_<answers stamp>_<judge>_<model>.json.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from eval.live_chat import LiveChat, run
from eval.run_retrieval import REPORTS, load_golden

METRICS = ("faithfulness", "answer_relevancy", "context_precision", "context_recall")
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
OLLAMA_BASE_URL = "http://127.0.0.1:11434/v1"


# ---- generate -------------------------------------------------------------------------------


async def generate(limit: int | None, top_n: int | None) -> Path:
    items = [g for g in load_golden() if g["answerable"]][:limit]
    out_items = []
    async with LiveChat(top_n=top_n) as chat:
        config = {
            "llm": chat.settings.llm_model,
            "embedder": chat.settings.embedding_model,
            "reranker": chat.settings.reranker_model,
            "top_n": top_n or 5,
        }
        for n, item in enumerate(items, 1):
            r = await chat.ask(item["user"], item["question"], item.get("history"))
            out_items.append(
                {
                    "id": item["id"],
                    "style": item.get("style"),
                    "question": item["question"],
                    "standalone": r.standalone,
                    "reference": item["reference_answer"],
                    "answered": r.answered_from_kb,
                    "route": r.route,
                    "permission_requested": r.permission_requested,
                    "answer": r.answer,
                    "contexts": r.contexts,
                }
            )
            print(f"{n:3}/{len(items)} {item['id']} answered={r.answered_from_kb}", flush=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = REPORTS / f"ragas_answers_{stamp}.json"
    REPORTS.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(
            {"date": stamp[:8], "config": config, "items": out_items}, indent=2, ensure_ascii=False
        ),
        encoding="utf-8",
    )
    answered = sum(i["answered"] for i in out_items)
    print(f"answered from the KB: {answered}/{len(out_items)}\nanswers: {out}")
    return out


# ---- judge ----------------------------------------------------------------------------------


def judge_client(judge: str, rpm: float) -> Any:
    """AsyncOpenAI client for the judge, throttled to `rpm` requests per minute."""
    import httpx
    from openai import AsyncOpenAI

    from app.core.config import get_settings

    if judge == "gemini":
        key = get_settings().gemini_api_key
        if key is None:
            raise SystemExit("GEMINI_API_KEY is not set in .env")
        api_key, base_url = key.get_secret_value(), GEMINI_BASE_URL
    else:
        api_key, base_url = "ollama", OLLAMA_BASE_URL

    gap = 60.0 / rpm if rpm > 0 else 0.0
    lock = asyncio.Lock()
    last = [0.0]

    async def throttle(_request: httpx.Request) -> None:
        async with lock:
            wait = last[0] + gap - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            last[0] = time.monotonic()

    http = httpx.AsyncClient(timeout=300, event_hooks={"request": [throttle]})
    return AsyncOpenAI(api_key=api_key, base_url=base_url, http_client=http, max_retries=6)


class LocalEmbeddings:
    """RAGAS embedding interface over the app's BGE-M3 (runs locally)."""

    def __init__(self, device: str) -> None:
        from app.core.config import get_settings
        from app.ml import registry

        self.model = get_settings().embedding_model
        self.device = registry.resolve_device(device)

    def embed_text(self, text: str, **_: Any) -> list[float]:
        from app.ml import registry

        return [float(x) for x in registry.embed([text], self.model, self.device)[0]]

    async def aembed_text(self, text: str, **kwargs: Any) -> list[float]:
        return self.embed_text(text, **kwargs)

    def embed_texts(self, texts: list[str], **_: Any) -> list[list[float]]:
        from app.ml import registry

        return [[float(x) for x in v] for v in registry.embed(texts, self.model, self.device)]

    async def aembed_texts(self, texts: list[str], **kwargs: Any) -> list[list[float]]:
        return self.embed_texts(texts, **kwargs)


def build_metrics(judge: str, model: str, rpm: float, mode: str, device: str) -> dict[str, Any]:
    import instructor
    from ragas.embeddings.base import BaseRagasEmbedding
    from ragas.llms import llm_factory
    from ragas.metrics.collections import (
        AnswerRelevancy,
        ContextPrecision,
        ContextRecall,
        Faithfulness,
    )

    llm = llm_factory(
        model,
        provider="openai",
        client=judge_client(judge, rpm),
        adapter="instructor",
        mode=instructor.Mode[mode.upper()],
        temperature=0,
        max_tokens=8192,  # Gemini's thinking tokens count towards it
        # qwen3 would otherwise spend the whole budget "thinking" before the JSON
        **({"reasoning_effort": "none"} if judge == "ollama" else {}),
    )
    emb = type("BgeM3Embeddings", (LocalEmbeddings, BaseRagasEmbedding), {})(device)
    return {
        "faithfulness": Faithfulness(llm=llm),
        "answer_relevancy": AnswerRelevancy(llm=llm, embeddings=emb),
        "context_precision": ContextPrecision(llm=llm),
        "context_recall": ContextRecall(llm=llm),
    }


async def score_item(metrics: dict[str, Any], item: dict[str, Any]) -> dict[str, float]:
    # the graph answers the standalone (condensed) question, so that is what is judged
    q = item["standalone"] or item["question"]
    args = {
        "faithfulness": {"user_input": q, "response": item["answer"],
                         "retrieved_contexts": item["contexts"]},
        "answer_relevancy": {"user_input": q, "response": item["answer"]},
        "context_precision": {"user_input": q, "reference": item["reference"],
                              "retrieved_contexts": item["contexts"]},
        "context_recall": {"user_input": q, "reference": item["reference"],
                           "retrieved_contexts": item["contexts"]},
    }  # fmt: skip
    out = {}
    for name in METRICS:
        result = await metrics[name].ascore(**args[name])
        out[name] = round(float(result.value), 4)
    return out


def newest_answers() -> Path:
    files = sorted(REPORTS.glob("ragas_answers_*.json"))
    if not files:
        raise SystemExit("No answers yet: uv run python -m eval.run_ragas generate")
    return files[-1]


async def judge(args: argparse.Namespace) -> Path:
    answers_path = Path(args.answers) if args.answers else newest_answers()
    answers = json.loads(answers_path.read_text(encoding="utf-8"))
    stamp = answers_path.stem.removeprefix("ragas_answers_")
    safe_model = args.model.replace("/", "-").replace(":", "-")
    out = REPORTS / f"ragas_scores_{stamp}_{args.judge}_{safe_model}.json"
    state = (
        json.loads(out.read_text(encoding="utf-8"))
        if out.exists()
        else {"answers": answers_path.name, "judge": args.judge, "model": args.model, "items": {}}
    )
    metrics = build_metrics(args.judge, args.model, args.rpm, args.mode, args.device)
    todo = [i for i in answers["items"] if i["answered"] and i["id"] not in state["items"]]
    print(f"to score: {len(todo)} (already scored: {len(state['items'])})", flush=True)
    for n, item in enumerate(todo, 1):
        try:
            scores = await score_item(metrics, item)
        except Exception as exc:  # quota, network or an unparseable judge reply
            print(f"stopped at {item['id']}: {type(exc).__name__}: {str(exc)[:300]}")
            print("progress saved; run the same command again to resume")
            break
        state["items"][item["id"]] = {"style": item["style"], **scores}
        state["summary"] = summarise(answers, state)
        out.write_text(json.dumps(state, indent=2), encoding="utf-8")
        print(f"{n:3}/{len(todo)} {item['id']} {scores}", flush=True)
    state["summary"] = summarise(answers, state)
    out.write_text(json.dumps(state, indent=2), encoding="utf-8")
    print(json.dumps(state["summary"], indent=2))
    print(f"scores: {out}")
    return out


def summarise(answers: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    items = answers["items"]
    scored = list(state["items"].values())
    answered = sum(i["answered"] for i in items)
    return {
        "answerable_items": len(items),
        "answered_from_kb": answered,
        "answer_rate": round(answered / max(len(items), 1), 3),
        "scored": len(scored),
        "complete": len(scored) == answered,
        **{m: round(statistics.mean(s[m] for s in scored), 3) if scored else None for m in METRICS},
    }


async def list_models(judge: str) -> None:
    client = judge_client(judge, 0)
    async for m in await client.models.list():
        print(m.id)


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = p.add_subparsers(dest="step", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--limit", type=int, help="only the first N answerable items (smoke run)")
    g.add_argument("--top-n", type=int, help="passages given to the LLM (default 5)")
    j = sub.add_parser("judge")
    j.add_argument("--judge", choices=["gemini", "ollama"], required=True)
    j.add_argument("--model", help="default: gemini-2.5-flash / qwen3:8b")
    j.add_argument("--answers", help="answers file (default: newest)")
    j.add_argument("--rpm", type=float, default=8.0, help="judge requests per minute")
    j.add_argument("--mode", default="json", help="instructor mode: json, md_json, tools")
    j.add_argument("--device", default="cpu", help="device for the BGE-M3 embeddings")
    lm = sub.add_parser("list-models")
    lm.add_argument("--judge", choices=["gemini", "ollama"], required=True)
    args = p.parse_args()

    if args.step == "generate":
        run(generate(args.limit, args.top_n))
    elif args.step == "judge":
        args.model = args.model or ("gemini-2.5-flash" if args.judge == "gemini" else "qwen3:8b")
        if args.judge == "ollama" and args.rpm == 8.0:
            args.rpm = 0  # local: no throttle
        run(judge(args))
    else:
        run(list_models(args.judge))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
