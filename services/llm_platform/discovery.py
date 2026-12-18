"""Discover configured providers via shared-libraries abstractions.

Never fabricates credit balances or reset times — unknown stays null.
Unsupported wallet APIs → balance_source=MANUAL_CHECK_REQUIRED (not free proof).
Does not enable purchases or top-ups.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

log = logging.getLogger("services.llm_platform.discovery")

CONTRACT_API_VERSION = "v1"


class BalanceSource(str, Enum):
    LOCAL_UNLIMITED = "LOCAL_UNLIMITED"
    PROVIDER_API = "PROVIDER_API"
    OPERATOR_ALLOWANCE = "OPERATOR_ALLOWANCE"
    UNKNOWN = "UNKNOWN"
    MANUAL_CHECK_REQUIRED = "MANUAL_CHECK_REQUIRED"


@dataclass
class ProviderDiscovery:
    provider: str
    configured: bool
    credential_present: bool
    credential_ok: bool | None  # None = not probed
    models: list[str] = field(default_factory=list)
    selected_model: str | None = None
    free_allowance_remaining: float | None = None
    free_allowance_unit: str | None = None
    credit_balance: float | None = None
    credit_expires_at: datetime | None = None
    quota_reset_at: datetime | None = None
    balance_source: str = BalanceSource.UNKNOWN.value
    rate_limit_remaining: int | None = None
    rate_limit_reset_at: datetime | None = None
    billing_restricted: bool = False
    spend_cap_usd: float | None = None  # operator-declared spend ceiling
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


def _google_api_key_present() -> bool:
    """GOOGLE_API_KEY or GEMINI_API_KEY (alias). Never returns values."""
    return bool(
        (os.getenv("GOOGLE_API_KEY") or "").strip()
        or (os.getenv("GEMINI_API_KEY") or "").strip()
    )


def credential_presence() -> dict[str, bool]:
    """Inspect whether secrets are configured — never return secret values."""
    return {
        "OPENAI_API_KEY": bool((os.getenv("OPENAI_API_KEY") or "").strip()),
        "GOOGLE_API_KEY": bool((os.getenv("GOOGLE_API_KEY") or "").strip()),
        "GEMINI_API_KEY": bool((os.getenv("GEMINI_API_KEY") or "").strip()),
        "GOOGLE_OR_GEMINI_RESOLVED": _google_api_key_present(),
        "GOOGLE_SEARCH_API_KEY": bool(
            (os.getenv("GOOGLE_SEARCH_API_KEY") or "").strip()
        ),
        "GOOGLE_SEARCH_ENGINE_ID": bool(
            (os.getenv("GOOGLE_SEARCH_ENGINE_ID") or "").strip()
        ),
        "LOCAL_BASE_URL": bool(
            (os.getenv("LOCAL_BASE_URL") or os.getenv("LOCAL_LLM_BASE_URL") or "").strip()
        ),
        "ANTHROPIC_API_KEY": bool((os.getenv("ANTHROPIC_API_KEY") or "").strip()),
        "AZURE_OPENAI_API_KEY": bool((os.getenv("AZURE_OPENAI_API_KEY") or "").strip()),
    }


def authorized_free_allowance(provider: str) -> tuple[float | None, str | None]:
    key = provider.upper()
    val = _env_float(f"ADK_{key}_FREE_ALLOWANCE")
    unit = (os.getenv(f"ADK_{key}_FREE_ALLOWANCE_UNIT") or "requests").strip() or None
    if val is None:
        return None, None
    return val, unit


def operator_spend_cap(provider: str) -> float | None:
    return _env_float(f"ADK_{provider.upper()}_SPEND_CAP_USD")


def paid_spend_blocked(provider: str) -> bool:
    if provider == "local":
        return False
    flag = (os.getenv(f"ADK_{provider.upper()}_ALLOW_PAID", "0") or "0").strip()
    return flag not in {"1", "true", "TRUE", "yes"}


def _balance_fields(
    *,
    provider: str,
    credit_balance: float | None,
    allowance: float | None,
    unit: str | None,
) -> tuple[float | None, str | None, str]:
    """Resolve balance + source. UNKNOWN ≠ free availability."""
    if provider == "local":
        return None, None, BalanceSource.LOCAL_UNLIMITED.value
    if credit_balance is not None:
        return credit_balance, unit, BalanceSource.PROVIDER_API.value
    if allowance is not None:
        return None, unit, BalanceSource.OPERATOR_ALLOWANCE.value
    # Chat/completions APIs do not expose wallet balance for OpenAI/Gemini
    return None, None, BalanceSource.MANUAL_CHECK_REQUIRED.value


def discover_local() -> ProviderDiscovery:
    from llm.providers.local import LocalProvider
    from services.llm_platform.policies import LOCAL_E4B_MODEL

    p = LocalProvider()
    health = p.health_check()
    models = list(health.get("models") or [])
    models = [m for m in models if "a4b" not in m.lower() and "26b" not in m.lower()]
    ok = health.get("status") == "ok"
    bal, unit, src = _balance_fields(
        provider="local", credit_balance=None, allowance=None, unit=None
    )
    return ProviderDiscovery(
        provider="local",
        configured=True,
        credential_present=True,
        credential_ok=ok,
        models=models or [LOCAL_E4B_MODEL],
        selected_model=LOCAL_E4B_MODEL,
        free_allowance_remaining=None,
        free_allowance_unit=unit,
        credit_balance=bal,
        balance_source=src,
        billing_restricted=False,
        probe_error=None if ok else str(health.get("error") or "local unhealthy"),
    )


def _openai_live_models(api_key: str) -> tuple[list[str], dict[str, Any]]:
    """Official /v1/models — returns ids + optional rate-limit header metadata."""
    import httpx

    meta: dict[str, Any] = {}
    with httpx.Client(timeout=8.0) as client:
        r = client.get(
            "https://api.openai.com/v1/models",
            headers={"Authorization": f"Bearer {api_key}"},
        )
    meta["http_status"] = r.status_code
    for h in ("x-ratelimit-remaining-requests", "x-ratelimit-reset-requests"):
        if h in r.headers:
            meta[h] = r.headers[h]
    if r.status_code >= 400:
        raise RuntimeError(f"OpenAI /v1/models HTTP {r.status_code}")
    data = r.json().get("data") or []
    ids = sorted({m.get("id") for m in data if m.get("id")})
    return ids, meta


def discover_openai() -> ProviderDiscovery:
    key = (os.getenv("OPENAI_API_KEY") or "").strip()
    allowance, unit = authorized_free_allowance("openai")
    spend_cap = operator_spend_cap("openai")
    present = bool(key)
    if not present:
        bal, u, src = _balance_fields(
            provider="openai", credit_balance=None, allowance=allowance, unit=unit
        )
        if allowance is None:
            src = BalanceSource.UNKNOWN.value
        return ProviderDiscovery(
            provider="openai",
            configured=False,
            credential_present=False,
            credential_ok=False,
            free_allowance_remaining=allowance,
            free_allowance_unit=u,
            credit_balance=bal,
            balance_source=src,
            billing_restricted=paid_spend_blocked("openai"),
            spend_cap_usd=spend_cap,
            probe_error="OPENAI_API_KEY not set",
        )
    try:
        from llm.providers.openai_provider import OpenAIProvider

        p = OpenAIProvider()
        mapped = [p.model_map[r] for r in p.model_map]
        live_ids, meta = _openai_live_models(key)
        # Prefer intersection of configured role models that exist remotely
        available = [m for m in mapped if m in live_ids] or mapped
        rate_rem = None
        if "x-ratelimit-remaining-requests" in meta:
            try:
                rate_rem = int(meta["x-ratelimit-remaining-requests"])
            except (TypeError, ValueError):
                rate_rem = None
        # Wallet balance is NOT returned by /v1/models — leave MANUAL_CHECK
        bal, u, src = _balance_fields(
            provider="openai", credit_balance=None, allowance=allowance, unit=unit
        )
        return ProviderDiscovery(
            provider="openai",
            configured=True,
            credential_present=True,
            credential_ok=True,
            models=available,
            selected_model=available[0] if available else mapped[0],
            free_allowance_remaining=allowance,
            free_allowance_unit=u,
            credit_balance=bal,
            balance_source=src,
            rate_limit_remaining=rate_rem,
            billing_restricted=paid_spend_blocked("openai"),
            spend_cap_usd=spend_cap,
            probe_error=None,
        )
    except Exception as exc:
        bal, u, src = _balance_fields(
            provider="openai", credit_balance=None, allowance=allowance, unit=unit
        )
        return ProviderDiscovery(
            provider="openai",
            configured=True,
            credential_present=True,
            credential_ok=False,
            free_allowance_remaining=allowance,
            free_allowance_unit=u,
            credit_balance=bal,
            balance_source=src,
            billing_restricted=paid_spend_blocked("openai"),
            spend_cap_usd=spend_cap,
            probe_error=str(exc)[:500],
        )


def discover_google() -> ProviderDiscovery:
    # Prefer GOOGLE_API_KEY; GEMINI_API_KEY is an alias (resolved at bootstrap)
    key = (os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY") or "").strip()
    allowance, unit = authorized_free_allowance("google")
    spend_cap = operator_spend_cap("google")
    present = bool(key)
    if not present:
        bal, u, src = _balance_fields(
            provider="google", credit_balance=None, allowance=allowance, unit=unit
        )
        if allowance is None:
            src = BalanceSource.UNKNOWN.value
        return ProviderDiscovery(
            provider="google",
            configured=False,
            credential_present=False,
            credential_ok=False,
            free_allowance_remaining=allowance,
            free_allowance_unit=u,
            credit_balance=bal,
            balance_source=src,
            billing_restricted=paid_spend_blocked("google"),
            spend_cap_usd=spend_cap,
            probe_error="GOOGLE_API_KEY/GEMINI_API_KEY not set",
        )
    try:
        from llm.providers.google_provider import GoogleProvider

        p = GoogleProvider()
        health = p.health_check()
        ok = health.get("status") == "ok"
        mapped = [p.model_map[r] for r in p.model_map]
        # google-genai Client.models.list does not expose wallet credit
        bal, u, src = _balance_fields(
            provider="google", credit_balance=None, allowance=allowance, unit=unit
        )
        return ProviderDiscovery(
            provider="google",
            configured=True,
            credential_present=True,
            credential_ok=ok,
            models=mapped,
            selected_model=mapped[0] if mapped else None,
            free_allowance_remaining=allowance,
            free_allowance_unit=u,
            credit_balance=bal,
            balance_source=src,
            billing_restricted=paid_spend_blocked("google"),
            spend_cap_usd=spend_cap,
            probe_error=None if ok else str(health.get("error") or "google unhealthy"),
        )
    except Exception as exc:
        bal, u, src = _balance_fields(
            provider="google", credit_balance=None, allowance=allowance, unit=unit
        )
        return ProviderDiscovery(
            provider="google",
            configured=True,
            credential_present=True,
            credential_ok=False,
            free_allowance_remaining=allowance,
            free_allowance_unit=u,
            credit_balance=bal,
            balance_source=src,
            billing_restricted=paid_spend_blocked("google"),
            spend_cap_usd=spend_cap,
            probe_error=str(exc)[:500],
        )


def discover_all() -> list[ProviderDiscovery]:
    return [discover_local(), discover_openai(), discover_google()]


def discovery_as_dict(
    d: ProviderDiscovery,
    *,
    last_success_at: datetime | None = None,
    last_success_model: str | None = None,
) -> dict[str, Any]:
    from services.llm_platform.contract_bridge import (
        fetch_shared_provider_status,
        shared_contract_version,
    )
    from services.llm_platform.model_inventory import enrich_discovery_dict

    shared = fetch_shared_provider_status(d.provider)
    base = {
        "provider": d.provider,
        "configured": d.configured,
        "credential_present": d.credential_present,
        "credential_ok": d.credential_ok,
        "models": d.models,
        "selected_model": d.selected_model,
        "free_allowance_remaining": d.free_allowance_remaining,
        "free_allowance_unit": d.free_allowance_unit,
        "credit_balance": d.credit_balance,
        "credit_expires_at": d.credit_expires_at.isoformat()
        if d.credit_expires_at
        else None,
        "quota_reset_at": d.quota_reset_at.isoformat() if d.quota_reset_at else None,
        "balance_source": d.balance_source,
        "rate_limit_remaining": d.rate_limit_remaining,
        "rate_limit_reset_at": d.rate_limit_reset_at.isoformat()
        if d.rate_limit_reset_at
        else None,
        "billing_restricted": d.billing_restricted,
        "spend_cap_usd": d.spend_cap_usd,
        "probe_error": d.probe_error,
        "probed_at": d.probed_at.isoformat(),
        # Hard rule for consumers
        "unknown_balance_is_not_free": d.balance_source
        in {
            BalanceSource.UNKNOWN.value,
            BalanceSource.MANUAL_CHECK_REQUIRED.value,
        },
        "shared_libraries_contract_version": shared_contract_version(),
        "shared_contract_status": shared,
    }
    return enrich_discovery_dict(
        base,
        last_success_at=last_success_at,
        last_success_model=last_success_model,
    )
