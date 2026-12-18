"""Credit-aware provider status + deferred job resume APIs (versioned)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from auth.policy import policy_require
from config import get_settings
from database import get_db
from schemas.llm_platform import (
    DeferredJobListResponse,
    ProviderStatusResponse,
    ResumeJobsResponse,
)
from services.llm_platform.discovery import (
    CONTRACT_API_VERSION,
    credential_presence,
    discover_all,
    discovery_as_dict,
)
from services.llm_platform.policies import RoutingPolicy
from services.llm_platform.router import CreditAwareRouter
from services.llm_platform import deferred as deferred_jobs
from services.llm_platform import status_store
from services.pipeline_runner import PipelineRunner

router = APIRouter()
_runner = PipelineRunner()


def _policy() -> RoutingPolicy:
    settings = get_settings()
    try:
        return RoutingPolicy(str(settings.routing_policy).upper())
    except ValueError:
        return RoutingPolicy.CREDIT_FIRST


async def _build_status_response(db: AsyncSession) -> ProviderStatusResponse:
    from datetime import datetime

    from services.llm_platform.model_inventory import freshness_from_timestamp

    settings = get_settings()
    policy = _policy()
    router_impl = CreditAwareRouter(
        policy=policy,
        allow_external=bool(settings.review_allow_external),
    )
    discovery = await router_impl.refresh_discovery(db)
    rows = await status_store.list_statuses(db)
    statuses = [status_store.row_as_dict(r) for r in rows]

    # Provider-state freshness: newest persisted updated_at
    newest_state = None
    for r in rows:
        ts = getattr(r, "updated_at", None)
        if ts is not None and (newest_state is None or ts > newest_state):
            newest_state = ts
    state_fresh = freshness_from_timestamp(newest_state)

    # Discovery freshness: newest probed_at from live discovery payloads
    newest_probe = None
    for d in discovery:
        raw = d.get("probed_at")
        if not raw:
            continue
        try:
            ts = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except ValueError:
            continue
        if newest_probe is None or ts > newest_probe:
            newest_probe = ts
    disc_fresh = freshness_from_timestamp(newest_probe)

    return ProviderStatusResponse(
        api_version=CONTRACT_API_VERSION,
        providers=statuses,
        discovery=discovery,
        credentials_present=credential_presence(),
        routing_policy=policy.value,
        review_allow_external=bool(settings.review_allow_external),
        provider_state_freshness=state_fresh["freshness"],
        discovery_freshness=disc_fresh["freshness"],
        provider_state_observed_at=state_fresh["observed_at"],
        discovery_observed_at=disc_fresh["observed_at"],
    )


@router.get(
    "/v1/status",
    response_model=ProviderStatusResponse,
    summary="Versioned provider status for SVG consumers (v1)",
)
async def provider_status_v1(
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(policy_require("autonogada", "review")),
) -> ProviderStatusResponse:
    """SSOT status: selected_model, next_retry_at, reset_source, balance_source, blocked_reason."""
    return await _build_status_response(db)


@router.get(
    "/providers",
    response_model=ProviderStatusResponse,
    summary="Discover providers + persisted recovery status (alias of /v1/status)",
)
async def list_providers(
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(policy_require("autonogada", "review")),
) -> ProviderStatusResponse:
    return await _build_status_response(db)


@router.get(
    "/deferred",
    response_model=DeferredJobListResponse,
    summary="List deferred LLM jobs awaiting provider recovery",
)
async def list_deferred(
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(policy_require("autonogada", "review")),
) -> DeferredJobListResponse:
    from sqlalchemy import select
    from models.llm_platform import DeferredLlmJob

    all_deferred = list(
        await db.scalars(
            select(DeferredLlmJob)
            .where(DeferredLlmJob.status.in_(["deferred", "running"]))
            .order_by(DeferredLlmJob.created_at.desc())
            .limit(100)
        )
    )
    return DeferredJobListResponse(
        api_version=CONTRACT_API_VERSION,
        jobs=[deferred_jobs.job_as_dict(j) for j in all_deferred],
    )


@router.post(
    "/deferred/resume",
    response_model=ResumeJobsResponse,
    summary="Resume due deferred review/correct jobs",
)
async def resume_deferred(
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(policy_require("autonogada", "review")),
) -> ResumeJobsResponse:
    resumed = await deferred_jobs.resume_due_jobs(db, runner=_runner, limit=10)
    return ResumeJobsResponse(api_version=CONTRACT_API_VERSION, resumed=resumed)


@router.get(
    "/discovery/live",
    summary="One-shot live discovery without requiring DB rows (probe only)",
)
async def live_discovery(
    _: dict = Depends(policy_require("autonogada", "review")),
) -> dict:
    from datetime import datetime

    from services.llm_platform.model_inventory import freshness_from_timestamp

    providers = [discovery_as_dict(d) for d in discover_all()]
    newest = None
    for d in providers:
        raw = d.get("probed_at")
        if not raw:
            continue
        try:
            ts = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except ValueError:
            continue
        if newest is None or ts > newest:
            newest = ts
    disc_fresh = freshness_from_timestamp(newest)
    return {
        "api_version": CONTRACT_API_VERSION,
        "credentials_present": credential_presence(),
        "providers": providers,
        "discovery_freshness": disc_fresh["freshness"],
        "discovery_observed_at": disc_fresh["observed_at"],
        "note": (
            "credit_balance is null unless a provider API returns it; "
            "MANUAL_CHECK_REQUIRED / UNKNOWN is not proof of free availability. "
            "loaded/inference layers use explicit provenance; UNKNOWN ≠ available."
        ),
    }


@router.get(
    "/v1/env-status",
    summary="Classify owner .env keys (ACTIVE/ALIAS/UNUSED/CONFLICT/NOT_IMPLEMENTED)",
)
async def env_status(
    _: dict = Depends(policy_require("autonogada", "review")),
) -> dict:
    """Never returns secret values — names and classification only."""
    from services.llm_platform.env_bootstrap import bootstrap_llm_env

    result = bootstrap_llm_env()
    return {
        "api_version": CONTRACT_API_VERSION,
        **result.as_dict(),
    }


@router.get(
    "/v1/cse-status",
    summary="Google Custom Search quota (separate from Gemini LLM)",
)
async def cse_status(
    _: dict = Depends(policy_require("autonogada", "review")),
) -> dict:
    from dataclasses import asdict

    from services.llm_platform.cse_quota import cse_status as _cse

    st = _cse()
    return {
        "api_version": CONTRACT_API_VERSION,
        "cse": asdict(st),
        "note": "CSE quota is independent of ADK_GOOGLE_* LLM free-allowance counters",
    }
