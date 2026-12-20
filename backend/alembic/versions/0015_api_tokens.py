"""Widget keys: read-only tokens for the Mac widget (and similar), one per device.

Non-destructive: adds one table. Only a SHA-256 hash of each key is stored. Like sign-in
sessions, keys are looked up before anyone is signed in, so the table isn't under row-level
security; the app always filters it by the signed-in user.

Revision ID: 0015_api_tokens
Revises: 0014_recovery_code
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op

revision = "0015_api_tokens"
down_revision = "0014_recovery_code"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "api_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("prefix", sa.String(12), nullable=False),  # first characters, so a key can be recognised
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("scope", sa.String(20), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_api_tokens_token_hash"),
        sa.CheckConstraint("scope IN ('widget:read')", name="ck_api_tokens_scope"),
    )
    op.create_index("ix_api_tokens_user_id", "api_tokens", ["user_id"])
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON api_tokens TO steady_app")


def downgrade() -> None:
    op.drop_index("ix_api_tokens_user_id", "api_tokens")
    op.drop_table("api_tokens")
