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
    # Additive freshness (XPN-001) — separate provider-state vs discovery
    provider_state_freshness: str = "UNKNOWN"
    discovery_freshness: str = "UNKNOWN"
    provider_state_observed_at: str | None = None
    discovery_observed_at: str | None = None
    freshness_note: str = (
        "provider_state_freshness from persisted status updated_at; "
        "discovery_freshness from live probe probed_at. STALE after 120s."
    )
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
