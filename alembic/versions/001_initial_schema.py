"""Initial schema — users, resumes, analyses

Revision ID: 001
Revises:
Create Date: 2026-04-18
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id",              sa.String(),                  primary_key=True),
        sa.Column("email",           sa.String(),                  nullable=False),
        sa.Column("hashed_password", sa.String(),                  nullable=False),
        sa.Column("created_at",      sa.DateTime(timezone=True),   nullable=True),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "resumes",
        sa.Column("id",             sa.String(),                 primary_key=True),
        sa.Column("user_id",        sa.String(),                 sa.ForeignKey("users.id"), nullable=False),
        sa.Column("filename",       sa.String(),                 nullable=False),
        sa.Column("size_bytes",     sa.Integer(),                nullable=False),
        sa.Column("page_count",     sa.Integer(),                nullable=True),
        sa.Column("extracted_text", sa.Text(),                   nullable=True),
        sa.Column("created_at",     sa.DateTime(timezone=True),  nullable=True),
    )
    op.create_index("ix_resumes_user_id", "resumes", ["user_id"])

    op.create_table(
        "analyses",
        sa.Column("id",             sa.String(),                 primary_key=True),
        sa.Column("resume_id",      sa.String(),                 sa.ForeignKey("resumes.id"), nullable=False),
        sa.Column("status",         sa.String(),                 nullable=False, server_default="pending"),
        sa.Column("model",          sa.String(),                 nullable=False),
        sa.Column("prompt_version", sa.String(),                 nullable=False, server_default="v1"),
        sa.Column("result",         sa.Text(),                   nullable=True),
        sa.Column("error",          sa.Text(),                   nullable=True),
        sa.Column("created_at",     sa.DateTime(timezone=True),  nullable=True),
        sa.Column("completed_at",   sa.DateTime(timezone=True),  nullable=True),
    )
    op.create_index("ix_analyses_resume_id", "analyses", ["resume_id"])


def downgrade() -> None:
    op.drop_index("ix_analyses_resume_id", table_name="analyses")
    op.drop_table("analyses")

    op.drop_index("ix_resumes_user_id", table_name="resumes")
    op.drop_table("resumes")

    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
