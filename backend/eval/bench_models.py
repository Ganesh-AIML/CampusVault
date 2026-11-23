"""Phase 0 hardware benchmark (RTX 4050 Laptop, 6 GB VRAM).

Answers two questions with measurements instead of guesses:
1. Which local LLM? (generation speed + tool-calling reliability)
2. Where do the embedder (BGE-M3) and reranker run: on the GPU next to the LLM, or on the CPU?

Scenarios, per model:
  llm_only  LLM alone on the GPU. Also runs the tool-calling test.
  ml_gpu    Embedder + reranker loaded on the GPU first (as the API will at startup), then
            the LLM. Ollama sees less free VRAM and may put some layers on the CPU.
  ml_cpu    Embedder + reranker on the CPU, LLM alone on the GPU.

Calls Ollama's REST API directly: the same /api/chat (+ tools) request LangChain's ChatOllama
sends, so speeds come from Ollama's own counters. All prompts and texts are synthetic.

Usage, from backend/ with Ollama running:
    uv run python -m eval.bench_models
    uv run python -m eval.bench_models --models qwen3:8b --scenarios llm_only
Writes eval/reports/bench_models_<UTC timestamp>.json and prints Markdown rows.
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import platform
import statistics
import subprocess
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx2

from app.core.config import get_settings

os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

REPORTS_DIR = Path(__file__).parent / "reports"
DEFAULT_MODELS = ["qwen3:8b"]  # ADR-022; the 2026-11-23 run also used llama3.1:8b
SCENARIOS = ("llm_only", "ml_gpu", "ml_cpu")
PLACEMENT = {
    "llm_only": "GPU / none / none",
    "ml_gpu": "GPU / GPU / GPU",
    "ml_cpu": "GPU / CPU / CPU",
}

# ---------------------------------------------------------------- synthetic sample text
# Sample: not an official TCET document. Fictional rules used only to create realistic load.
SAMPLE_SECTIONS = [
    "1. Attendance. Students must attend at least 75% of lectures and practicals in each course "
    "to be eligible for the End Semester Examination. Attendance is computed per course, not as "
    "an aggregate. Up to 10% condonation may be granted by the Principal on medical grounds, "
    "supported by a certificate from a registered medical practitioner submitted within seven "
    "days of rejoining. Students below the threshold are detained for that course.",
    "2. In Semester Evaluation. Each theory course has two In Semester Examinations of 20 marks "
    "each and continuous assessment worth 20 marks, made up of assignments, quizzes and class "
    "participation. The better of the two ISE scores is counted. A student absent from an ISE "
    "for a valid reason may apply to the Head of Department for a re-test within five working "
    "days, with supporting documents.",
    "3. End Semester Examination. The ESE carries 60 marks and lasts three hours for theory "
    "courses. A student must score at least 40% in the ESE and 40% overall to pass a course. "
    "Practical and oral examinations are conducted by an internal and an external examiner. "
    "Hall tickets are issued only to students who have cleared fees and attendance requirements.",
    "4. Allowed to Keep Terms (ATKT). A student who fails in up to two courses of a semester may "
    "be promoted to the next semester under ATKT. A student with backlogs in more than two "
    "courses of the previous year is not allowed to enter the following year until the backlog "
    "count is reduced. ATKT examinations are held along with the regular ESE schedule.",
    "5. Revaluation and Photocopy. A student may apply for a photocopy of the ESE answer book "
    "within seven days of the result, paying 300 rupees per course. Revaluation may be requested "
    "within ten days of receiving the photocopy, paying 500 rupees per course. Marks change only "
    "if the difference between the original and revalued marks exceeds 10% of the maximum marks.",
    "6. Grading. Marks are converted to grade points on a ten point scale: O (10) for 85 and "
    "above, A+ (9) for 75 to 84, A (8) for 65 to 74, B+ (7) for 55 to 64, B (6) for 50 to 54, "
    "C (5) for 45 to 49, P (4) for 40 to 44 and F (0) below 40. The SGPA is the credit weighted "
    "average of grade points; the CGPA is the credit weighted average across all semesters.",
    "7. Credits. A four year B.Tech programme requires 160 credits. One credit equals one hour of "
    "lecture or two hours of practical per week over the semester. Students may earn up to 20 "
    "credits through approved online courses, which are mapped to programme electives by the "
    "Board of Studies at the start of each academic year.",
    "8. Internship. Every student must complete an internship of at least eight weeks before the "
    "start of the final year, which carries 4 credits. The internship report is evaluated by a "
    "faculty mentor and an industry supervisor. Students must submit the completion certificate "
    "and report to the Training and Placement Cell within fifteen days of finishing.",
    "9. Academic Integrity. Copying in an examination, impersonation and plagiarism in "
    "assignments are offences. A first offence leads to cancellation of the paper concerned. A "
    "repeat offence may lead to cancellation of the whole examination and suspension for one "
    "semester, as decided by the Unfair Means Inquiry Committee after hearing the student.",
    "10. Grievances. Students may raise academic grievances with the course teacher first, then "
    "the Head of Department, and finally the Student Grievance Redressal Committee. Grievances "
    "about examinations must be filed within fifteen days of the result. The committee replies "
    "in writing within thirty days.",
]

RAG_QUESTIONS = [
    "Explain the full rules for a student who is short of attendance and also failed two courses.",
    "Explain how a student's final grade and CGPA are calculated, step by step.",
    "Explain the complete process and costs if a student is unhappy with their ESE marks.",
]

RAG_SYSTEM = (
    "You answer questions for college faculty using only the context. Cite sections like [3]. "
    "If the context does not contain the answer, say so."
)

# ---------------------------------------------------------------- tool-calling test
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search the public web. Use when the request needs current or external "
            "information that is not in the user's documents.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Short search query, no personal data",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "summarize_document",
            "description": "Summarise one document (the user's own or a college document) by name.",
            "parameters": {
                "type": "object",
                "properties": {
                    "document_name": {
                        "type": "string",
                        "description": "Name or title of the document",
                    }
                },
                "required": ["document_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_my_documents",
            "description": "List the documents the user uploaded to their private knowledge base.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
]

TOOL_SYSTEM = (
    "You are the assistant for faculty at a college. The college knowledge base and the user's "
    "private documents were already searched for the latest message and nothing relevant was "
    "found. Use a tool when the request needs one. For greetings, thanks or simple writing help, "
    "reply directly without tools."
)

# (prompt, expected tool or None when no tool should be called)
TOOL_CASES: list[tuple[str, str | None]] = [
    (
        "What are the latest AICTE guidelines on internship credits for engineering students?",
        "web_search",
    ),
    ("Search the web for the current repo rate set by the RBI.", "web_search"),
    ("What is the last date to apply for GATE 2027?", "web_search"),
    ("Find the latest news about University of Mumbai exam results.", "web_search"),
    ("What's the weather forecast for Mumbai tomorrow?", "web_search"),
    ("Who won the most recent Smart India Hackathon in the software edition?", "web_search"),
    ("Look up the official steps of the NAAC accreditation process.", "web_search"),
    ("What is the newest stable version of Python and when was it released?", "web_search"),
    ("Has the UGC changed the Academic Bank of Credits rules this year?", "web_search"),
    ("Which free plagiarism checkers do researchers recommend right now?", "web_search"),
    ("Summarise the ESE Nov-Dec 2026 circular.", "summarize_document"),
    ("Give me a short summary of the Faculty Leave Policy document.", "summarize_document"),
    ("Can you summarize my research proposal draft?", "summarize_document"),
    ("TL;DR of the Hostel Rules please.", "summarize_document"),
    ("Summarize the key points of the odd semester Academic Calendar.", "summarize_document"),
    ("Which documents have I uploaded?", "list_my_documents"),
    ("List my files.", "list_my_documents"),
    ("Show me all the documents in my private knowledge base.", "list_my_documents"),
    ("Did I upload any files yet? What are they called?", "list_my_documents"),
    ("What documents do I have stored here?", "list_my_documents"),
    ("Thanks, that was helpful!", None),
    ("Hi, good morning.", None),
    ("Rephrase this more politely: 'Submit the form now.'", None),
    ("Translate the word 'attendance' into Hindi.", None),
    ("Write a one-line thank-you note to a colleague who covered my lecture.", None),
]

TOOL_SCHEMAS = {t["function"]["name"]: t["function"]["parameters"] for t in TOOLS}


def classify_tool_response(expected: str | None, tool_calls: list[dict[str, Any]]) -> str:
    """Outcome for one prompt. 'valid' / 'correct_no_call' are the successes."""
    if expected is None:
        return "correct_no_call" if not tool_calls else "unneeded_call"
    if not tool_calls:
        return "no_call"
    fn = tool_calls[0].get("function", {})
    if fn.get("name") != expected:
        return "wrong_tool"
    args = fn.get("arguments", {})
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            return "invalid_args"
    schema = TOOL_SCHEMAS[expected]
    if not isinstance(args, dict) or set(args) - set(schema["properties"]):
        return "invalid_args"
    for key in schema["required"]:
        value = args.get(key)
        if not isinstance(value, str) or not value.strip():
            return "invalid_args"
    return "valid"


# ---------------------------------------------------------------- GPU monitoring
def gpu_query(fields: str) -> list[str]:
    out = subprocess.run(
        ["nvidia-smi", f"--query-gpu={fields}", "--format=csv,noheader,nounits"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [x.strip() for x in out.strip().splitlines()[0].split(",")]


def gpu_used_mib() -> int:
    return int(gpu_query("memory.used")[0])


class VramSampler:
    """Polls nvidia-smi in a background thread and keeps the peak (MiB, whole GPU)."""

    def __init__(self, interval_s: float = 0.25) -> None:
        self.interval_s = interval_s
        self.peak_mib = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self._stop.is_set():
            self.peak_mib = max(self.peak_mib, gpu_used_mib())
            self._stop.wait(self.interval_s)

    def __enter__(self) -> VramSampler:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        self._thread.join()
        self.peak_mib = max(self.peak_mib, gpu_used_mib())


# ---------------------------------------------------------------- Ollama helpers
class Ollama:
    def __init__(self, base_url: str) -> None:
        self.base = base_url.rstrip("/")
        self.http = httpx2.Client(timeout=900)

    def version(self) -> str:
        return self.http.get(f"{self.base}/api/version").raise_for_status().json()["version"]

    def show(self, model: str) -> dict[str, Any]:
        return (
            self.http.post(f"{self.base}/api/show", json={"model": model}).raise_for_status().json()
        )

    def digest(self, model: str) -> str | None:
        tags = self.http.get(f"{self.base}/api/tags").raise_for_status().json()["models"]
        return next((m["digest"][:12] for m in tags if m["name"] == model), None)

    def ps(self) -> list[dict[str, Any]]:
        return self.http.get(f"{self.base}/api/ps").raise_for_status().json().get("models", [])

    def unload_all(self, wait_s: float = 60) -> None:
        for m in self.ps():
            self.http.post(
                f"{self.base}/api/generate", json={"model": m["name"], "keep_alive": 0}
            ).raise_for_status()
        deadline = time.monotonic() + wait_s
        while self.ps() and time.monotonic() < deadline:
            time.sleep(0.5)
        time.sleep(2)  # let the driver release the memory before taking a baseline

    def chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        *,
        num_ctx: int,
        num_predict: int,
        tools: list[dict[str, Any]] | None = None,
        think: bool | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "keep_alive": "15m",
            "options": {
                "num_ctx": num_ctx,
                "num_predict": num_predict,
                "temperature": 0,
                "seed": 42,
            },
        }
        if tools:
            body["tools"] = tools
        if think is not None:
            body["think"] = think
        return self.http.post(f"{self.base}/api/chat", json=body).raise_for_status().json()


def per_second(count: int | None, duration_ns: int | None) -> float | None:
    if not count or not duration_ns:
        return None
    return count / (duration_ns / 1e9)


def bench_generation(
    ollama: Ollama, model: str, num_ctx: int, runs: int, gen_tokens: int, think: bool | None
) -> dict[str, Any]:
    warm = ollama.chat(
        model, [{"role": "user", "content": "Say OK."}], num_ctx=num_ctx, num_predict=4, think=think
    )
    gen, prompt, prompt_tokens, out_tokens = [], [], [], []
    for i in range(runs):
        # Rotate sections so every run re-processes the whole prompt (no prefix-cache reuse).
        k = (i * 3) % len(SAMPLE_SECTIONS)
        context = "\n\n".join(SAMPLE_SECTIONS[k:] + SAMPLE_SECTIONS[:k])
        question = RAG_QUESTIONS[i % len(RAG_QUESTIONS)]
        r = ollama.chat(
            model,
            [
                {"role": "system", "content": RAG_SYSTEM},
                {
                    "role": "user",
                    "content": f"Context:\n{context}\n\nQuestion: {question}\n"
                    "Answer in detail, in about 250 words.",
                },
            ],
            num_ctx=num_ctx,
            num_predict=gen_tokens,
            think=think,
        )
        gen.append(per_second(r.get("eval_count"), r.get("eval_duration")))
        prompt.append(per_second(r.get("prompt_eval_count"), r.get("prompt_eval_duration")))
        prompt_tokens.append(r.get("prompt_eval_count"))
        out_tokens.append(r.get("eval_count"))
    return {
        "load_s": round(warm.get("load_duration", 0) / 1e9, 2),
        "gen_tok_s_runs": [round(x, 1) for x in gen if x],
        "gen_tok_s_median": round(statistics.median(x for x in gen if x), 1),
        "prompt_tok_s_median": round(statistics.median(x for x in prompt if x), 1),
        "prompt_tokens": prompt_tokens,
        "output_tokens": out_tokens,
    }


def bench_tools(ollama: Ollama, model: str, num_ctx: int, think: bool | None) -> dict[str, Any]:
    cases = []
    for prompt, expected in TOOL_CASES:
        r = ollama.chat(
            model,
            [{"role": "system", "content": TOOL_SYSTEM}, {"role": "user", "content": prompt}],
            num_ctx=num_ctx,
            num_predict=512,
            tools=TOOLS,
            think=think,
        )
        calls = r.get("message", {}).get("tool_calls") or []
        cases.append(
            {
                "prompt": prompt,
                "expected": expected,
                "outcome": classify_tool_response(expected, calls),
                "calls": [c.get("function") for c in calls],
                "latency_s": round(r.get("total_duration", 0) / 1e9, 2),
            }
        )
    positives = [c for c in cases if c["expected"]]
    negatives = [c for c in cases if not c["expected"]]
    return {
        "valid_calls": sum(c["outcome"] == "valid" for c in positives),
        "positives": len(positives),
        "correct_no_calls": sum(c["outcome"] == "correct_no_call" for c in negatives),
        "negatives": len(negatives),
        "outcomes": {
            o: sum(c["outcome"] == o for c in cases) for o in sorted({c["outcome"] for c in cases})
        },
        "latency_s_median": round(statistics.median(c["latency_s"] for c in cases), 2),
        "cases": cases,
    }


# ---------------------------------------------------------------- embedder + reranker
def make_chunks(n: int, words_per_chunk: int = 225) -> list[str]:
    """~300-token chunks (the planned child-chunk size) cut from the sample text."""
    words = " ".join(SAMPLE_SECTIONS).split()
    return [
        " ".join(words[(i * 37 + j) % len(words)] for j in range(words_per_chunk)) for i in range(n)
    ]


def load_ml(embedder: str, reranker: str, device: str) -> tuple[Any, Any, float]:
    import torch
    from sentence_transformers import CrossEncoder, SentenceTransformer

    dtype = torch.float16 if device == "cuda" else torch.float32
    t0 = time.perf_counter()
    emb = SentenceTransformer(embedder, device=device, model_kwargs={"torch_dtype": dtype})
    emb.max_seq_length = 512
    rr = CrossEncoder(reranker, device=device, max_length=512, model_kwargs={"torch_dtype": dtype})
    q, chunks = "warm up", make_chunks(2)
    emb.encode([q])
    rr.predict([(q, chunks[0])])
    return emb, rr, round(time.perf_counter() - t0, 1)


def bench_ml(emb: Any, rr: Any, device: str) -> dict[str, Any]:
    import torch

    def sync() -> None:
        if device == "cuda":
            torch.cuda.synchronize()

    query = "What is the minimum attendance required to sit for the end semester exam?"
    chunks = make_chunks(64)

    q_ms = []
    for _ in range(20):
        t = time.perf_counter()
        emb.encode([query], normalize_embeddings=True)
        sync()
        q_ms.append((time.perf_counter() - t) * 1000)

    t = time.perf_counter()
    emb.encode(chunks, batch_size=16, normalize_embeddings=True)
    sync()
    batch_s = time.perf_counter() - t

    pairs = [(query, c) for c in chunks[:20]]
    rr_ms = []
    for _ in range(10):
        t = time.perf_counter()
        rr.predict(pairs, batch_size=20)
        sync()
        rr_ms.append((time.perf_counter() - t) * 1000)

    return {
        "query_embed_ms_p50": round(statistics.median(q_ms), 1),
        "embed_64_chunks_s": round(batch_s, 2),
        "chunks_per_s": round(64 / batch_s, 1),
        "rerank_20_ms_p50": round(statistics.median(rr_ms), 1),
    }


def free_torch() -> None:
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except ImportError:
        pass


# ---------------------------------------------------------------- runner
def run_scenario(
    ollama: Ollama, args: argparse.Namespace, model: str, scenario: str, think: bool | None
) -> dict[str, Any]:
    ollama.unload_all()
    free_torch()
    result: dict[str, Any] = {
        "model": model,
        "scenario": scenario,
        "placement": PLACEMENT[scenario],
        "vram_baseline_mib": gpu_used_mib(),
    }
    emb = rr = None
    with VramSampler() as sampler:
        if scenario != "llm_only":
            device = "cuda" if scenario == "ml_gpu" else "cpu"
            emb, rr, result["ml_load_s"] = load_ml(args.embedder, args.reranker, device)
            result["vram_after_ml_mib"] = gpu_used_mib()
        result["generation"] = bench_generation(
            ollama, model, args.num_ctx, args.gen_runs, args.gen_tokens, think
        )
        loaded = next((m for m in ollama.ps() if m["name"] == model), {})
        size, size_vram = loaded.get("size", 0), loaded.get("size_vram", 0)
        result["llm_size_mib"] = round(size / 2**20)
        result["llm_vram_mib"] = round(size_vram / 2**20)
        result["llm_gpu_fraction"] = round(size_vram / size, 3) if size else None
        if emb is not None:
            result["ml"] = bench_ml(
                emb, rr, "cuda" if scenario == "ml_gpu" else "cpu"
            )  # LLM still resident
        if scenario == "llm_only" and not args.skip_tools:
            result["tools"] = bench_tools(ollama, model, args.num_ctx, think)
    result["vram_peak_mib"] = sampler.peak_mib
    del emb, rr
    free_torch()
    return result


def environment(ollama: Ollama) -> dict[str, Any]:
    name, driver, total = gpu_query("name,driver_version,memory.total")
    env = {
        "gpu": name,
        "driver": driver,
        "vram_total_mib": int(total),
        "ollama": ollama.version(),
        "os": platform.platform(),
        "python": platform.python_version(),
    }
    try:
        import sentence_transformers
        import torch

        env.update(
            torch=torch.__version__,
            cuda=torch.version.cuda,
            sentence_transformers=sentence_transformers.__version__,
        )
    except ImportError:
        pass
    return env


def markdown_rows(report: dict[str, Any]) -> list[str]:
    date = report["created_utc"][:10]
    rows = []
    for r in report["results"]:
        gen = r["generation"]
        tools = r.get("tools")
        ml = r.get("ml", {})
        frac = r["llm_gpu_fraction"]
        cells = [
            date,
            r["model"],
            r["placement"],
            gen["gen_tok_s_median"],
            gen["prompt_tok_s_median"],
            f"{frac:.0%}" if frac is not None else "?",
            (
                f"{tools['valid_calls']}/{tools['positives']} valid, "
                f"{tools['correct_no_calls']}/{tools['negatives']} no-call"
            )
            if tools
            else "",
            r["vram_peak_mib"],
            ml.get("query_embed_ms_p50", ""),
            ml.get("rerank_20_ms_p50", ""),
        ]
        rows.append("| " + " | ".join(str(c) for c in cells) + " |")
    return rows


def main() -> None:
    s = get_settings()
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--models", nargs="+", default=DEFAULT_MODELS)
    p.add_argument("--scenarios", nargs="+", choices=SCENARIOS, default=list(SCENARIOS))
    p.add_argument("--num-ctx", type=int, default=s.llm_num_ctx)
    p.add_argument("--gen-runs", type=int, default=3)
    p.add_argument("--gen-tokens", type=int, default=256)
    p.add_argument("--embedder", default=s.embedding_model)
    p.add_argument("--reranker", default=s.reranker_model)
    p.add_argument("--ollama-url", default=s.ollama_base_url)
    p.add_argument("--skip-tools", action="store_true")
    args = p.parse_args()

    ollama = Ollama(args.ollama_url)
    report: dict[str, Any] = {
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "script": "backend/eval/bench_models.py",
        "config": {k: v for k, v in vars(args).items() if k != "ollama_url"},
        "env": environment(ollama),
        "models": {},
        "results": [],
    }
    for model in args.models:
        info = ollama.show(model)
        caps = info.get("capabilities", [])
        think = False if "thinking" in caps else None  # answer directly; no hidden reasoning
        report["models"][model] = {
            "digest": ollama.digest(model),
            "capabilities": caps,
            "parameter_size": info.get("details", {}).get("parameter_size"),
            "quantization": info.get("details", {}).get("quantization_level"),
            "think": think,
        }
        for scenario in args.scenarios:
            print(f"[{datetime.now():%H:%M:%S}] {model} / {scenario} ...", flush=True)
            report["results"].append(run_scenario(ollama, args, model, scenario, think))
    ollama.unload_all()

    REPORTS_DIR.mkdir(exist_ok=True)
    stamp = report["created_utc"].replace(":", "").replace("-", "")[:15]
    out = REPORTS_DIR / f"bench_models_{stamp}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nReport: {out}\n")
    print(
        "| Date | Model | Placement (LLM / embedder / reranker) | Gen tok/s | Prompt tok/s | "
        "LLM on GPU | Tool calls | Peak VRAM (MiB) | Query embed p50 (ms) | Rerank 20 p50 (ms) |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|")
    print("\n".join(markdown_rows(report)))


if __name__ == "__main__":
    main()
