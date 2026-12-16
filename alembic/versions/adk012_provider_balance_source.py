"""adk012 — provider balance_source, selected_model, spend_cap."""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "adk012_provider_balance_source"
down_revision: Union[str, None] = "adk011_llm_platform"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "adk_provider_status",
        sa.Column("balance_source", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "adk_provider_status",
        sa.Column("selected_model", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "adk_provider_status",
        sa.Column("spend_cap_usd", sa.Float(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("adk_provider_status", "spend_cap_usd")
    op.drop_column("adk_provider_status", "selected_model")
    op.drop_column("adk_provider_status", "balance_source")
