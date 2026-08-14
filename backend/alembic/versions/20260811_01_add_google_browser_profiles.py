"""add google browser profiles

Revision ID: 20260811_01
Revises:
Create Date: 2026-08-11
"""

from typing import Optional, Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20260811_01"
down_revision: Optional[str] = None
branch_labels: Optional[Union[str, Sequence[str]]] = None
depends_on: Optional[Union[str, Sequence[str]]] = None


def upgrade() -> None:
    op.create_table(
        "google_browser_profiles",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("target_origin", sa.String(length=2048), nullable=False),
        sa.Column("login_url", sa.String(length=2048), nullable=True),
        sa.Column("masked_email", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("encrypted_profile_path", sa.String(length=2048), nullable=True),
        sa.Column("last_saved_at", sa.DateTime(), nullable=True),
        sa.Column("last_verified_at", sa.DateTime(), nullable=True),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "target_origin", name="uq_google_browser_profiles_user_origin"
        ),
    )
    op.create_index(
        op.f("ix_google_browser_profiles_status"),
        "google_browser_profiles",
        ["status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_google_browser_profiles_user_id"),
        "google_browser_profiles",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_google_browser_profiles_user_id"), table_name="google_browser_profiles")
    op.drop_index(op.f("ix_google_browser_profiles_status"), table_name="google_browser_profiles")
    op.drop_table("google_browser_profiles")
