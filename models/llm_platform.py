"""Credit-aware LLM platform persistence (provider status + deferred jobs)."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class ProviderStatusRow(Base):
    """Persisted provider availability / recovery state.

    Credit balances and reset times are only stored when observed or
    operator-declared — never fabricated.
    """

    __tablename__ = "adk_provider_status"

    provider: Mapped[str] = mapped_column(String(32), primary_key=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="unknown"
    )  # available | cooldown | blocked | unknown
    blocked_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_kind: Mapped[str | None] = mapped_column(String(32), nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reset_source: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )  # retry_after_header | operator_allowance | probe | none
    credit_balance: Mapped[float | None] = mapped_column(Float, nullable=True)
    credit_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    balance_source: Mapped[str | None] = mapped_column(
        String(32), nullable=True, default="UNKNOWN"
    )
    selected_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    free_allowance_remaining: Mapped[float | None] = mapped_column(Float, nullable=True)
    free_allowance_unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    spend_cap_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    billing_restricted: Mapped[bool] = mapped_column(Boolean, default=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DeferredLlmJob(Base):
    """Resumable verification/correction work waiting on provider recovery."""

    __tablename__ = "adk_deferred_llm_jobs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    job_type: Mapped[str] = mapped_column(String(32), nullable=False)  # review|correct
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="deferred"
    )  # deferred|running|completed|failed|cancelled
    code_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    language: Mapped[str] = mapped_column(String(32), default="python")
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    preferred_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    blocked_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    result_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5)
    resume_after: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
