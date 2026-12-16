"""Discover configured providers via shared-libraries abstractions.

Never fabricates credit balances or reset times — unknown stays null.
Does not enable purchases or top-ups. Tracks only operator-authorized
free allowances from Settings / env.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

log = logging.getLogger("services.llm_platform.discovery")


@dataclass
class ProviderDiscovery:
    provider: str
    configured: bool
    credential_ok: bool | None  # None = not probed
    models: list[str] = field(default_factory=list)
    # Authorized free allowance remaining (units); None = unknown / not set
    free_allowance_remaining: float | None = None
    free_allowance_unit: str | None = None  # "usd" | "requests" | "tokens"
    credit_balance: float | None = None  # only when provider API returned it
    credit_expires_at: datetime | None = None  # only when known
    quota_reset_at: datetime | None = None  # only when known
    billing_restricted: bool = False  # True when paid spend is blocked by policy
    probe_error: str | None = None
    probed_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


def _env_float(name: str) -> float | None:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def authorized_free_allowance(provider: str) -> tuple[float | None, str | None]:
    """Operator-declared free/authorized allowance — not a live billing balance."""
    key = provider.upper()
    val = _env_float(f"ADK_{key}_FREE_ALLOWANCE")
    unit = (os.getenv(f"ADK_{key}_FREE_ALLOWANCE_UNIT") or "requests").strip() or None
    if val is None:
        return None, None
    return val, unit


def paid_spend_blocked(provider: str) -> bool:
    """Default True — no unapproved paid usage. Local is always free."""
    if provider == "local":
        return False
    flag = (os.getenv(f"ADK_{provider.upper()}_ALLOW_PAID", "0") or "0").strip()
    return flag not in {"1", "true", "TRUE", "yes"}


def discover_local() -> ProviderDiscovery:
    from llm.providers.local import LocalProvider

    p = LocalProvider()
    health = p.health_check()
    models = list(health.get("models") or [])
    # Never list A4B as auto-selectable for review routing
    models = [m for m in models if "a4b" not in m.lower() and "26b" not in m.lower()]
    ok = health.get("status") == "ok"
    return ProviderDiscovery(
        provider="local",
        configured=True,
        credential_ok=ok,
        models=models or [p.model_map[next(iter(p.model_map))]],
        free_allowance_remaining=None,  # unlimited local
        free_allowance_unit=None,
        credit_balance=None,
        billing_restricted=False,
        probe_error=None if ok else str(health.get("error") or "local unhealthy"),
    )


def discover_openai() -> ProviderDiscovery:
    key = (os.getenv("OPENAI_API_KEY") or "").strip()
    allowance, unit = authorized_free_allowance("openai")
    if not key:
        return ProviderDiscovery(
            provider="openai",
            configured=False,
            credential_ok=False,
            free_allowance_remaining=allowance,
            free_allowance_unit=unit,
            billing_restricted=paid_spend_blocked("openai"),
            probe_error="OPENAI_API_KEY not set",
        )
    try:
        from llm.providers.openai_provider import OpenAIProvider

        p = OpenAIProvider()
        health = p.health_check()
        ok = health.get("status") == "ok"
        models = [p.model_map[r] for r in p.model_map]
        # Live /v1/models already probed inside health_check; credit balance unknown
        return ProviderDiscovery(
            provider="openai",
            configured=True,
            credential_ok=ok,
            models=models,
            free_allowance_remaining=allowance,
            free_allowance_unit=unit,
            credit_balance=None,  # OpenAI chat API does not expose wallet balance
            billing_restricted=paid_spend_blocked("openai"),
            probe_error=None if ok else str(health.get("error") or "openai unhealthy"),
        )
    except Exception as exc:
        return ProviderDiscovery(
            provider="openai",
            configured=True,
            credential_ok=False,
            free_allowance_remaining=allowance,
            free_allowance_unit=unit,
            billing_restricted=paid_spend_blocked("openai"),
            probe_error=str(exc),
        )


def discover_google() -> ProviderDiscovery:
    key = (os.getenv("GOOGLE_API_KEY") or "").strip()
    allowance, unit = authorized_free_allowance("google")
    if not key:
        return ProviderDiscovery(
            provider="google",
            configured=False,
            credential_ok=False,
            free_allowance_remaining=allowance,
            free_allowance_unit=unit,
            billing_restricted=paid_spend_blocked("google"),
            probe_error="GOOGLE_API_KEY not set",
        )
    try:
        from llm.providers.google_provider import GoogleProvider

        p = GoogleProvider()
        health = p.health_check()
        ok = health.get("status") == "ok"
        models = [p.model_map[r] for r in p.model_map]
        return ProviderDiscovery(
            provider="google",
            configured=True,
            credential_ok=ok,
            models=models,
            free_allowance_remaining=allowance,
            free_allowance_unit=unit,
            credit_balance=None,  # do not invent Gemini free-tier balance
            billing_restricted=paid_spend_blocked("google"),
            probe_error=None if ok else str(health.get("error") or "google unhealthy"),
        )
    except Exception as exc:
        return ProviderDiscovery(
            provider="google",
            configured=True,
            credential_ok=False,
            free_allowance_remaining=allowance,
            free_allowance_unit=unit,
            billing_restricted=paid_spend_blocked("google"),
            probe_error=str(exc),
        )


def discover_all() -> list[ProviderDiscovery]:
    return [discover_local(), discover_openai(), discover_google()]


def discovery_as_dict(d: ProviderDiscovery) -> dict[str, Any]:
    return {
        "provider": d.provider,
        "configured": d.configured,
        "credential_ok": d.credential_ok,
        "models": d.models,
        "free_allowance_remaining": d.free_allowance_remaining,
        "free_allowance_unit": d.free_allowance_unit,
        "credit_balance": d.credit_balance,
        "credit_expires_at": d.credit_expires_at.isoformat()
        if d.credit_expires_at
        else None,
        "quota_reset_at": d.quota_reset_at.isoformat() if d.quota_reset_at else None,
        "billing_restricted": d.billing_restricted,
        "probe_error": d.probe_error,
        "probed_at": d.probed_at.isoformat(),
    }
