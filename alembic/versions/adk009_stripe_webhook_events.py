"""adk009 — Stripe webhook event ledger (B-8 idempotency)."""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "adk009_stripe_webhook_events"
down_revision: Union[str, None] = "adk008_stripe_r2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "stripe_webhook_events",
        sa.Column("id", sa.String(length=128), primary_key=True),
        sa.Column("event_type", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("action", sa.String(length=64), nullable=False, server_default="received"),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_stripe_webhook_events_received_at",
        "stripe_webhook_events",
        ["received_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_stripe_webhook_events_received_at", table_name="stripe_webhook_events")
    op.drop_table("stripe_webhook_events")
