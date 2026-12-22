"""add projects and the project document scope (ADR-025)

Revision ID: ea2f1f63d545
Revises: 76a90f87cc5e
Create Date: 2026-12-22 12:19:17.758935

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "ea2f1f63d545"
down_revision: str | Sequence[str] | None = "76a90f87cc5e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


OLD_SCOPE = "scope IN ('global', 'private')"
NEW_SCOPE = "scope IN ('global', 'private', 'project')"
OLD_SCOPE_OWNER = (
    "(scope = 'global' AND owner_id IS NULL) OR (scope = 'private' AND owner_id IS NOT NULL)"
)
NEW_SCOPE_OWNER = (
    "(scope = 'global' AND owner_id IS NULL AND project_id IS NULL) "
    "OR (scope = 'private' AND owner_id IS NOT NULL AND project_id IS NULL) "
    "OR (scope = 'project' AND owner_id IS NOT NULL AND project_id IS NOT NULL)"
)


def upgrade() -> None:
    """Projects table; project_id on documents and threads; the 'project' document scope;
    duplicate detection per knowledge base now includes the project."""
    op.create_table(
        "projects",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("owner_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_projects_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_projects")),
    )
    op.create_index("ix_projects_owner_id_updated_at", "projects", ["owner_id", "updated_at"])

    op.add_column("documents", sa.Column("project_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_documents_project_id_projects"),
        "documents",
        "projects",
        ["project_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_documents_project_id", "documents", ["project_id"])
    op.drop_constraint(op.f("uq_documents_owner_id_sha256"), "documents", type_="unique")
    op.create_unique_constraint(
        op.f("uq_documents_owner_id_project_id_sha256"),
        "documents",
        ["owner_id", "project_id", "sha256"],
        postgresql_nulls_not_distinct=True,
    )
    op.drop_constraint(op.f("ck_documents_scope"), "documents", type_="check")
    op.create_check_constraint(op.f("ck_documents_scope"), "documents", NEW_SCOPE)
    op.drop_constraint(op.f("ck_documents_scope_owner"), "documents", type_="check")
    op.create_check_constraint(op.f("ck_documents_scope_owner"), "documents", NEW_SCOPE_OWNER)

    op.add_column("threads", sa.Column("project_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_threads_project_id_projects"),
        "threads",
        "projects",
        ["project_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_threads_project_id", "threads", ["project_id"])


def downgrade() -> None:
    """Removes every project with its threads and documents (rows only: run the app's project
    delete first if the files and index entries should go too)."""
    op.drop_index("ix_threads_project_id", table_name="threads")
    op.drop_constraint(op.f("fk_threads_project_id_projects"), "threads", type_="foreignkey")
    op.execute("DELETE FROM threads WHERE project_id IS NOT NULL")
    op.drop_column("threads", "project_id")

    op.execute("DELETE FROM documents WHERE project_id IS NOT NULL")
    op.drop_constraint(op.f("ck_documents_scope_owner"), "documents", type_="check")
    op.create_check_constraint(op.f("ck_documents_scope_owner"), "documents", OLD_SCOPE_OWNER)
    op.drop_constraint(op.f("ck_documents_scope"), "documents", type_="check")
    op.create_check_constraint(op.f("ck_documents_scope"), "documents", OLD_SCOPE)
    op.drop_constraint(op.f("uq_documents_owner_id_project_id_sha256"), "documents", type_="unique")
    op.create_unique_constraint(
        op.f("uq_documents_owner_id_sha256"),
        "documents",
        ["owner_id", "sha256"],
        postgresql_nulls_not_distinct=True,
    )
    op.drop_index("ix_documents_project_id", table_name="documents")
    op.drop_constraint(op.f("fk_documents_project_id_projects"), "documents", type_="foreignkey")
    op.drop_column("documents", "project_id")

    op.drop_index("ix_projects_owner_id_updated_at", table_name="projects")
    op.drop_table("projects")
