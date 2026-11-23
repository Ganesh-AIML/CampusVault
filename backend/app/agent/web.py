"""Web search through the self-hosted SearXNG (ADR-008). Called only after the user approved
the exact, PII-scrubbed query. Only the query leaves the machine; result snippets come back and
are reranked locally against the user's question."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class WebResult:
    title: str
    url: str
    snippet: str


async def searxng_search(http: Any, base_url: str, query: str, k: int = 8) -> list[WebResult]:
    resp = await http.get(
        f"{base_url}/search",
        params={"q": query, "format": "json", "language": "en", "safesearch": 1},
        timeout=15.0,
    )
    resp.raise_for_status()
    out = []
    for r in resp.json().get("results", []):
        snippet = " ".join((r.get("content") or "").split())
        if r.get("url") and snippet:
            out.append(WebResult(r.get("title") or r["url"], r["url"], snippet[:1200]))
        if len(out) >= k:
            break
    return out
