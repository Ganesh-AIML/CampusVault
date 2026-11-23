"""Merge golden-set parts into eval/datasets/golden.jsonl, validate them against the corpus
sources, assign ids, and fill page numbers from the rendered manifest.

Usage, from backend/:
    uv run python -m eval.build_golden            # merge parts/*.jsonl -> golden.jsonl
    uv run python -m eval.build_golden --check    # validate golden.jsonl only
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from scripts.generate_sample_docs import load_corpus

DATASETS = Path(__file__).resolve().parent / "datasets"
PARTS = DATASETS / "parts"
GOLDEN = DATASETS / "golden.jsonl"
MANIFEST = Path(__file__).resolve().parents[2] / "data" / "sample_corpus" / "manifest.json"

USERS = {"faculty_mehta", "faculty_shah", "faculty_iyer"}
STYLES = {
    "exact_term",
    "paraphrase",
    "number_date",
    "multi_part",
    "follow_up",
    "unanswerable",
    "isolation",
}
REQUIRED = ("user", "question", "answerable", "kb", "relevant", "reference_answer", "style")
DASHES = re.compile("[–—]")


def validate(items: list[dict[str, Any]]) -> list[str]:
    docs = {d.id: d for d in load_corpus()}
    sections = {d.id: {n for n, _ in d.sections()} for d in docs.values()}
    errors: list[str] = []
    seen_questions: set[str] = set()
    for n, item in enumerate(items, start=1):
        where = item.get("id", f"item {n}")

        def err(msg: str, where: str = where) -> None:
            errors.append(f"{where}: {msg}")

        missing = [k for k in REQUIRED if k not in item]
        if missing:
            err(f"missing {missing}")
            continue
        if item["user"] not in USERS:
            err(f"unknown user {item['user']}")
        if item["style"] not in STYLES:
            err(f"unknown style {item['style']}")
        q = " ".join(item["question"].lower().split())
        if q in seen_questions:
            err("duplicate question")
        seen_questions.add(q)
        for key in ("question", "reference_answer"):
            if DASHES.search(item[key]):
                err(f"em or en dash in {key}")
        if item["style"] == "follow_up" and not item.get("history"):
            err("follow_up needs history")

        kb, answerable, rel = item["kb"], item["answerable"], item["relevant"]
        if answerable:
            if kb not in ("global", "private") or not rel:
                err("answerable items need kb global/private and relevant sections")
            if not any(r.get("grade") == 2 for r in rel):
                err("needs at least one grade-2 section")
        else:
            if rel:
                err("unanswerable items must have no relevant sections")
            if item["style"] == "isolation":
                leak = docs.get(item.get("leak_doc", ""))
                if leak is None or leak.meta.get("owner") in (None, item["user"]):
                    err("isolation probe needs leak_doc owned by another user")
            elif kb != "none":
                err("unanswerable items use kb none")
        for r in rel:
            doc = docs.get(r.get("doc", ""))
            if doc is None:
                err(f"unknown doc {r.get('doc')}")
                continue
            if r.get("section") not in sections[doc.id]:
                err(f"{doc.id} has no section {r.get('section')}")
            if r.get("grade") not in (1, 2):
                err("grade must be 1 or 2")
            owner = doc.meta.get("owner")
            if owner and owner != item["user"]:
                err(f"cites {doc.id}, which {item['user']} cannot read")
            if r.get("grade") == 2 and kb == "global" and owner:
                err("kb global but answered from a private doc")
    return errors


def fill_pages(items: list[dict[str, Any]]) -> int:
    if not MANIFEST.exists():
        return 0
    pages = {
        (e["id"], s["number"]): s["page"]
        for e in json.loads(MANIFEST.read_text(encoding="utf-8"))
        for s in e["sections"]
    }
    filled = 0
    for item in items:
        for r in item["relevant"]:
            r["page"] = pages.get((r["doc"], r["section"]))
            filled += r["page"] is not None
    return filled


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    if args.check:
        items = load_jsonl(GOLDEN)
    else:
        items = [it for part in sorted(PARTS.glob("*.jsonl")) for it in load_jsonl(part)]
        for n, it in enumerate(items, start=1):
            it.pop("id", None)
            items[n - 1] = {"id": f"g-{n:03d}", **it}
    errors = validate(items)
    for e in errors:
        print(e)
    if errors:
        print(f"{len(errors)} problems")
        return 1
    if not args.check:
        filled = fill_pages(items)
        GOLDEN.write_text(
            "".join(json.dumps(it, ensure_ascii=False) + "\n" for it in items), encoding="utf-8"
        )
        print(f"wrote {len(items)} items to {GOLDEN} ({filled} section pages filled)")
    counts: dict[str, int] = {}
    for it in items:
        counts[it["style"]] = counts.get(it["style"], 0) + 1
    kbs: dict[str, int] = {}
    for it in items:
        key = f"{it['kb']}/{'answerable' if it['answerable'] else 'not'}"
        kbs[key] = kbs.get(key, 0) + 1
    print("styles:", counts)
    print("kb:", kbs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
