"""Schemas for credit-aware LLM platform APIs."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ProviderStatusResponse(BaseModel):
    api_version: str = "v1"
    providers: list[dict[str, Any]] = Field(default_factory=list)
    discovery: list[dict[str, Any]] = Field(default_factory=list)
    credentials_present: dict[str, bool] = Field(
        default_factory=dict,
        description="Boolean presence only — never includes secret values",
    )
    routing_policy: str = "CREDIT_FIRST"
    review_allow_external: bool = False
    paid_spend_note: str = (
        "No automatic purchases or top-ups. Paid spend requires "
        "ADK_<PROVIDER>_ALLOW_PAID=1 and remaining free allowance. "
        "UNKNOWN/MANUAL_CHECK_REQUIRED balance is not free availability."
    )


class DeferredJobListResponse(BaseModel):
    api_version: str = "v1"
    jobs: list[dict[str, Any]] = Field(default_factory=list)


class ResumeJobsResponse(BaseModel):
    api_version: str = "v1"
    resumed: list[dict[str, Any]] = Field(default_factory=list)
