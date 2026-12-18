"""Persist / load provider recovery state."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.llm_platform import ProviderStatusRow
from services.llm_platform.discovery import ProviderDiscovery
from services.llm_platform.errors import ClassifiedError, blocked_reason_for

log = logging.getLogger("services.llm_platform.status_store")

# Bounded defaults when provider did not supply Retry-After (still not a fabricated quota reset)
_DEFAULT_COOLDOWN_S = {
    "rate_limit": 30,
    "service_outage": 60,
    "timeout": 45,
    "unknown_provider_error": 60,
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def upsert_from_discovery(
    db: AsyncSession, discovery: ProviderDiscovery
) -> ProviderStatusRow:
    row = await db.get(ProviderStatusRow, discovery.provider)
    if row is None:
        row = ProviderStatusRow(provider=discovery.provider)
        db.add(row)
    if discovery.credential_ok:
        if row.status != "cooldown" or (
            row.next_retry_at and row.next_retry_at <= _utcnow()
        ):
            row.status = "available"
            row.blocked_reason = None
            row.error_kind = None
    elif discovery.configured and discovery.credential_ok is False:
        if discovery.probe_error and "API_KEY" in (discovery.probe_error or ""):
            row.status = "blocked"
            row.blocked_reason = "authentication_error"
            row.error_kind = "authentication"
        else:
            row.status = "blocked" if discovery.configured else "unknown"
            row.blocked_reason = row.blocked_reason or "probe_failed"
    # Only copy balances / expirations when discovery actually has them
    if discovery.credit_balance is not None:
        row.credit_balance = discovery.credit_balance
    if discovery.credit_expires_at is not None:
        row.credit_expires_at = discovery.credit_expires_at
    if discovery.free_allowance_remaining is not None:
        row.free_allowance_remaining = discovery.free_allowance_remaining
    if discovery.free_allowance_unit is not None:
        row.free_allowance_unit = discovery.free_allowance_unit
    row.billing_restricted = bool(discovery.billing_restricted)
    # Always persist balance_source (may be MANUAL_CHECK_REQUIRED / UNKNOWN)
    if getattr(discovery, "balance_source", None):
        row.balance_source = discovery.balance_source
    if getattr(discovery, "selected_model", None):
        row.selected_model = discovery.selected_model
    if getattr(discovery, "spend_cap_usd", None) is not None:
        row.spend_cap_usd = discovery.spend_cap_usd
    if discovery.quota_reset_at is not None:
        row.next_retry_at = discovery.quota_reset_at
        row.reset_source = "probe"
    await db.flush()
    return row


async def record_success(db: AsyncSession, provider: str) -> None:
    row = await db.get(ProviderStatusRow, provider)
    if row is None:
        row = ProviderStatusRow(provider=provider)
        db.add(row)
    row.status = "available"
    row.blocked_reason = None
    row.error_kind = None
    row.consecutive_failures = 0
    row.last_error = None
    row.last_success_at = _utcnow()
    row.next_retry_at = None
    await db.flush()


async def record_failure(
    db: AsyncSession,
    provider: str,
    classified: ClassifiedError,
    *,
    circuit_threshold: int = 3,
) -> ProviderStatusRow:
    row = await db.get(ProviderStatusRow, provider)
    if row is None:
        row = ProviderStatusRow(provider=provider)
        db.add(row)
    row.consecutive_failures = int(row.consecutive_failures or 0) + 1
    row.last_error = classified.message[:2000]
    row.error_kind = classified.kind.value
    reason = blocked_reason_for(classified.kind)
    row.blocked_reason = reason

    if classified.kind.value in {
        "authentication",
        "credit_exhausted",
        "daily_quota",
        "spend_cap",
    }:
        row.status = "blocked"
        if classified.retry_after_s is not None:
            row.next_retry_at = _utcnow() + timedelta(seconds=classified.retry_after_s)
            row.reset_source = "retry_after_header"
        else:
            # Do not invent quota reset — leave null; operator/probe must refresh
            row.next_retry_at = None
            row.reset_source = "none"
    elif row.consecutive_failures >= circuit_threshold or classified.kind.value in {
        "rate_limit",
        "service_outage",
        "timeout",
    }:
        row.status = "cooldown"
        if classified.retry_after_s is not None:
            row.next_retry_at = _utcnow() + timedelta(seconds=classified.retry_after_s)
            row.reset_source = "retry_after_header"
        else:
            secs = _DEFAULT_COOLDOWN_S.get(reason, 60)
            row.next_retry_at = _utcnow() + timedelta(seconds=secs)
            row.reset_source = "circuit_breaker_default"
    await db.flush()
    return row


async def consume_free_allowance(
    db: AsyncSession, provider: str, units: float = 1.0
) -> None:
    """Decrement operator-declared free allowance after a successful paid-path call."""
    if provider == "local":
        return
    row = await db.get(ProviderStatusRow, provider)
    if row is None or row.free_allowance_remaining is None:
        return
    row.free_allowance_remaining = max(0.0, float(row.free_allowance_remaining) - units)
    if row.free_allowance_remaining <= 0 and row.billing_restricted:
        row.status = "blocked"
        row.blocked_reason = "credit_exhausted"
        row.error_kind = "credit_exhausted"
        row.reset_source = "operator_allowance"
        row.next_retry_at = None
    await db.flush()


async def list_statuses(db: AsyncSession) -> list[ProviderStatusRow]:
    res = await db.scalars(select(ProviderStatusRow).order_by(ProviderStatusRow.provider))
    return list(res)


def row_as_dict(row: ProviderStatusRow) -> dict[str, Any]:
    from services.llm_platform.model_inventory import (
        freshness_from_timestamp,
        inference_verified_for_provider,
        loaded_models_for_provider,
        policy_eligible_models,
    )

    balance_source = getattr(row, "balance_source", None) or "UNKNOWN"
    selected = getattr(row, "selected_model", None)
    # Persisted rows may not carry full model lists — keep empty rather than invent
    discovered: list[str] = []
    if selected:
        discovered = [selected]
    eligible, eligible_note = policy_eligible_models(
        provider=row.provider,
        discovered=discovered,
        balance_source=balance_source,
        free_allowance_remaining=row.free_allowance_remaining,
        credit_balance=row.credit_balance,
    )
    loaded = loaded_models_for_provider(
        provider=row.provider,
        discovered=discovered if row.provider == "local" else [],
    )
    # For persisted local status without live list, loaded is UNKNOWN unless we
    # have a models list on the row (we do not) — override local empty discovery
    if row.provider == "local" and not discovered:
        loaded = {
            "loaded_models": [],
            "loaded_models_status": "UNKNOWN",
            "loaded_models_provenance": "persisted_row_without_live_models_list",
        }
    inferred = inference_verified_for_provider(
        provider=row.provider,
        selected_model=selected,
        last_success_at=row.last_success_at,
        last_success_model=None,  # model id not persisted on success yet
    )
    state_fresh = freshness_from_timestamp(row.updated_at)
    return {
        "provider": row.provider,
        "status": row.status,
        "selected_model": selected,
        "models": discovered,
        "discovered_models": discovered,
        "policy_eligible_models": eligible,
        "policy_eligible_note": eligible_note,
        "loaded_models": loaded["loaded_models"],
        "loaded_models_status": loaded["loaded_models_status"],
        "loaded_models_provenance": loaded["loaded_models_provenance"],
        "inference_verified_models": inferred["inference_verified_models"],
        "inference_verified_status": inferred["inference_verified_status"],
        "inference_verified_provenance": inferred["inference_verified_provenance"],
        "inference_ok": inferred["inference_ok"],
        "blocked_reason": row.blocked_reason,
        "error_kind": row.error_kind,
        "next_retry_at": row.next_retry_at.isoformat() if row.next_retry_at else None,
        "reset_source": row.reset_source,
        "credit_balance": row.credit_balance,
        "credit_expires_at": row.credit_expires_at.isoformat()
        if row.credit_expires_at
        else None,
        "balance_source": balance_source,
        "free_allowance_remaining": row.free_allowance_remaining,
        "free_allowance_unit": row.free_allowance_unit,
        "spend_cap_usd": getattr(row, "spend_cap_usd", None),
        "billing_restricted": row.billing_restricted,
        "consecutive_failures": row.consecutive_failures,
        "last_error": (row.last_error or "")[:240] or None,
        "last_success_at": row.last_success_at.isoformat()
        if row.last_success_at
        else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "provider_state_freshness": state_fresh["freshness"],
        "provider_state_observed_at": state_fresh["observed_at"],
        "provider_state_freshness_provenance": state_fresh["freshness_provenance"],
        "unknown_balance_is_not_free": balance_source
        in {"UNKNOWN", "MANUAL_CHECK_REQUIRED"},
    }


def is_available(row: ProviderStatusRow | None, *, now: datetime | None = None) -> bool:
    if row is None:
        return True  # unknown → allow probe attempt
    now = now or _utcnow()
    if row.status == "available":
        return True
    if row.status == "cooldown" and row.next_retry_at and row.next_retry_at <= now:
        return True
    return False
