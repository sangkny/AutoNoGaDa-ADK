"""Schemas for credit-aware LLM platform APIs."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ProviderStatusResponse(BaseModel):
    providers: list[dict[str, Any]] = Field(default_factory=list)
    discovery: list[dict[str, Any]] = Field(default_factory=list)
    routing_policy: str = "CREDIT_FIRST"
    review_allow_external: bool = False
    paid_spend_note: str = (
        "No automatic purchases or top-ups. Paid spend requires "
        "ADK_<PROVIDER>_ALLOW_PAID=1 and remaining free allowance."
    )


class DeferredJobListResponse(BaseModel):
    jobs: list[dict[str, Any]] = Field(default_factory=list)


class ResumeJobsResponse(BaseModel):
    resumed: list[dict[str, Any]] = Field(default_factory=list)
