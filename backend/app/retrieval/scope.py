"""Knowledge-base scopes (ADR-004, ADR-025).

A scope is one isolated knowledge base with its own Chroma collection, BM25 index, upload folder
and KB version:
- global: the college KB (admin uploads), `kb_global`;
- private: one faculty member's KB, `kb_user_<user hex>`;
- project: one project's files, `kb_project_<project hex>` (owned by the project's owner).
Which scopes a request may read is decided from the verified user and a project row they own,
never from request input.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Literal

ScopeKind = Literal["global", "private", "project"]
GLOBAL_COLLECTION = "kb_global"


@dataclass(frozen=True)
class KbScope:
    kind: ScopeKind
    id: uuid.UUID | None = None  # owner id (private) or project id (project); None for global

    @classmethod
    def of(cls, owner_id: uuid.UUID | None, project_id: uuid.UUID | None = None) -> KbScope:
        """The scope a document belongs to, from its owner and project columns."""
        if project_id is not None:
            return cls("project", project_id)
        if owner_id is not None:
            return cls("private", owner_id)
        return cls("global")

    @property
    def collection(self) -> str:
        """Chroma collection and BM25 index name."""
        if self.kind == "global":
            return GLOBAL_COLLECTION
        assert self.id is not None
        return f"kb_user_{self.id.hex}" if self.kind == "private" else f"kb_project_{self.id.hex}"

    @property
    def key(self) -> str:
        """KB version key, also used in answer-cache keys."""
        if self.kind == "global":
            return "global"
        return f"user:{self.id}" if self.kind == "private" else f"project:{self.id}"
