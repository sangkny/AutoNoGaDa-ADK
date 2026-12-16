"""adk011 — credit-aware provider status + deferred LLM jobs."""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "adk011_llm_platform"
down_revision: Union[str, None] = "adk010_automation_evidence"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "adk_provider_status",
        sa.Column("provider", sa.String(length=32), primary_key=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="unknown"),
        sa.Column("blocked_reason", sa.String(length=64), nullable=True),
        sa.Column("error_kind", sa.String(length=32), nullable=True),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reset_source", sa.String(length=64), nullable=True),
        sa.Column("credit_balance", sa.Float(), nullable=True),
        sa.Column("credit_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("free_allowance_remaining", sa.Float(), nullable=True),
        sa.Column("free_allowance_unit", sa.String(length=32), nullable=True),
        sa.Column(
            "billing_restricted",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "consecutive_failures",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_table(
        "adk_deferred_llm_jobs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("job_type", sa.String(length=32), nullable=False),
        sa.Column(
            "status",
            sa.String(length=32),
            nullable=False,
            server_default="deferred",
        ),
        sa.Column("code_sha256", sa.String(length=64), nullable=False),
        sa.Column("language", sa.String(length=32), nullable=False, server_default="python"),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("preferred_provider", sa.String(length=32), nullable=True),
        sa.Column("blocked_reason", sa.String(length=64), nullable=True),
        sa.Column("result_json", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("resume_after", sa.DateTime(timezone=True), nullable=True),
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
    )
    op.create_index(
        "ix_adk_deferred_llm_jobs_code_sha256",
        "adk_deferred_llm_jobs",
        ["code_sha256"],
    )
    op.create_index(
        "ix_adk_deferred_llm_jobs_status",
        "adk_deferred_llm_jobs",
        ["status"],
    )


def downgrade() -> None:
    op.drop_index("ix_adk_deferred_llm_jobs_status", table_name="adk_deferred_llm_jobs")
    op.drop_index(
        "ix_adk_deferred_llm_jobs_code_sha256", table_name="adk_deferred_llm_jobs"
    )
    op.drop_table("adk_deferred_llm_jobs")
    op.drop_table("adk_provider_status")
