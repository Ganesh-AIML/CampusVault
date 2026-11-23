"""allow summarise route in query log

Revision ID: 76a90f87cc5e
Revises: c65b2b5c6743
Create Date: 2026-11-23 21:22:16.501963

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "76a90f87cc5e"
down_revision: str | Sequence[str] | None = "c65b2b5c6743"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


OLD = "route IN ('kb', 'web', 'refused', 'smalltalk', 'cache')"
NEW = "route IN ('kb', 'web', 'refused', 'smalltalk', 'cache', 'summarise')"


def upgrade() -> None:
    """Allow the summarise route (Phase 5 map-reduce summaries) in query_log."""
    op.drop_constraint(op.f("ck_query_log_route"), "query_log", type_="check")
    op.create_check_constraint(op.f("ck_query_log_route"), "query_log", NEW)


def downgrade() -> None:
    op.execute("DELETE FROM query_log WHERE route = 'summarise'")
    op.drop_constraint(op.f("ck_query_log_route"), "query_log", type_="check")
    op.create_check_constraint(op.f("ck_query_log_route"), "query_log", OLD)
