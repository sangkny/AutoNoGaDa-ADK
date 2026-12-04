"""adk010 — evidence-driven automation ledger."""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "adk010_automation_evidence"
down_revision: Union[str, None] = "adk009_stripe_webhook_events"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "adk_automation_evidence",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("task_id", sa.String(length=36), nullable=True),
        sa.Column("stage", sa.String(length=32), nullable=False),
        sa.Column("code_sha256", sa.String(length=64), nullable=False),
        sa.Column("related_code_sha256", sa.String(length=64), nullable=True),
        sa.Column("parent_evidence_id", sa.String(length=36), nullable=True),
        sa.Column("passed", sa.Boolean(), nullable=True),
        sa.Column("ontology_passed", sa.Boolean(), nullable=True),
        sa.Column("syntax_valid", sa.Boolean(), nullable=True),
        sa.Column("feedback", sa.Text(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("flags_json", sa.Text(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("tokens_estimated", sa.Integer(), nullable=True),
        sa.Column(
            "evaluator",
            sa.String(length=32),
            nullable=False,
            server_default="local_fixture",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["software_code_tasks.id"],
            ondelete="SET NULL",
        ),
    )
    op.create_index(
        "ix_adk_automation_evidence_task_id",
        "adk_automation_evidence",
        ["task_id"],
    )
    op.create_index(
        "ix_adk_automation_evidence_stage",
        "adk_automation_evidence",
        ["stage"],
    )
    op.create_index(
        "ix_adk_automation_evidence_code_sha256",
        "adk_automation_evidence",
        ["code_sha256"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_adk_automation_evidence_code_sha256",
        table_name="adk_automation_evidence",
    )
    op.drop_index(
        "ix_adk_automation_evidence_stage",
        table_name="adk_automation_evidence",
    )
    op.drop_index(
        "ix_adk_automation_evidence_task_id",
        table_name="adk_automation_evidence",
    )
    op.drop_table("adk_automation_evidence")
