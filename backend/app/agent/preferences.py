"""Long-term user preferences in the LangGraph Store (Postgres), namespace ("user", <id>, "prefs").

Saved only when the user asks explicitly ("remember that I teach SE AI&ML", "from now on answer
in bullet points"); never inferred silently. Up to MAX_PREFS, oldest dropped first. They are
added to the answer prompts and listed and deletable at /api/me/preferences. Like chats, they
are private to the user and stay on the machine.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

MAX_PREFS = 10
MAX_CHARS = 200


def namespace(user_id: uuid.UUID | str) -> tuple[str, ...]:
    return ("user", str(user_id), "prefs")


async def list_prefs(store: Any, user_id: uuid.UUID | str) -> list[dict[str, str]]:
    items = await store.asearch(namespace(user_id), limit=50)
    items = sorted(items, key=lambda it: it.value.get("created_at", ""))
    return [{"id": it.key, "text": it.value["text"]} for it in items]


async def add_pref(store: Any, user_id: uuid.UUID | str, text: str) -> str:
    text = " ".join(text.split())[:MAX_CHARS].rstrip(".")
    existing = await list_prefs(store, user_id)
    for old in existing[: max(0, len(existing) - MAX_PREFS + 1)]:
        await store.adelete(namespace(user_id), old["id"])
    key = uuid.uuid4().hex
    await store.aput(
        namespace(user_id), key, {"text": text, "created_at": datetime.now(UTC).isoformat()}
    )
    return text


async def delete_pref(store: Any, user_id: uuid.UUID | str, key: str) -> bool:
    if await store.aget(namespace(user_id), key) is None:
        return False
    await store.adelete(namespace(user_id), key)
    return True


def as_prompt(prefs: list[str]) -> str:
    if not prefs:
        return ""
    lines = "\n".join(f"- {p}" for p in prefs)
    return (
        "\n\nThe user's saved preferences (follow them unless they conflict with the rules "
        f"above):\n{lines}"
    )
