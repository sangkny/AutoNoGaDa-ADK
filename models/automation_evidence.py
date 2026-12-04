"""Evidence-driven automation ledger — binds review/execution to code SHA."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class AutomationEvidence(Base):
    """One stored evaluation or verification step for an exact code revision."""

    __tablename__ = "adk_automation_evidence"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    task_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("software_code_tasks.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # review | execution | fix | verify | cycle
    stage: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    code_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    related_code_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    parent_evidence_id: Mapped[str | None] = mapped_column(String(36), nullable=True)

    passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    ontology_passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    syntax_valid: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    # JSON text: stale, missing_evidence, failed_review, conflict_execution, ...
    flags_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tokens_estimated: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # local_fixture | llm | sandbox
    evaluator: Mapped[str] = mapped_column(String(32), nullable=False, default="local_fixture")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )
