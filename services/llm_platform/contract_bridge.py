"""Adopt shared-libraries ``llm.contracts`` v0.1.0 without duplicating taxonomy.

Maps contract ErrorClass / ProviderStatusRecord into ADK router/discovery shapes.
Never fabricates credit balances.
"""
from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger("services.llm_platform.contract_bridge")

CONTRACT_VERSION = "0.1.0"  # fallback if import fails


def shared_contract_version() -> str:
    try:
        from llm.contracts import CONTRACT_VERSION as v

        return str(v)
    except Exception:
        return CONTRACT_VERSION


def classify_via_shared(
    message: str,
    *,
    http_status: int | None = None,
    headers: dict[str, Any] | None = None,
) -> Any | None:
    """Return shared-libraries ClassifiedError or None if contracts unavailable."""
    try:
        from llm.contracts import classify_provider_error

        return classify_provider_error(
            message=message,
            http_status=http_status,
            headers=headers,
        )
    except Exception as exc:
        log.debug("llm.contracts classify unavailable: %s", type(exc).__name__)
        return None


_ERROR_CLASS_MAP = {
    "auth": "authentication",
    "rate_limit": "rate_limit",
    "quota_exhausted": "daily_quota",
    "credit_exhausted": "credit_exhausted",
    "timeout": "timeout",
    "network": "service_outage",
    "server": "service_outage",
    "model_unavailable": "unknown",
    "client": "unknown",
    "unknown": "unknown",
    "none": "unknown",
}


def map_shared_error_class(error_class: str) -> str:
    return _ERROR_CLASS_MAP.get(error_class, "unknown")


def fetch_shared_provider_status(provider: str) -> dict[str, Any] | None:
    """Official contract status probe — balances stay UNKNOWN unless reported."""
    try:
        from llm.contracts import fetch_provider_status
        from llm.base import LLMProvider

        name = provider.lower()
        enum = {
            "local": LLMProvider.LOCAL,
            "openai": LLMProvider.OPENAI,
            "google": LLMProvider.GOOGLE,
        }.get(name)
        if enum is None:
            return None
        rec = fetch_provider_status(enum)
        if hasattr(rec, "to_dict"):
            return rec.to_dict()
        # Best-effort field extract
        bal = getattr(rec, "credit_balance", None)
        return {
            "provider": name,
            "contract_version": shared_contract_version(),
            "availability": getattr(
                getattr(rec, "availability", None), "value", None
            ),
            "billing_state": getattr(
                getattr(rec, "billing_state", None), "value", None
            ),
            "credit_balance": getattr(bal, "value", None) if bal else None,
            "credit_provenance": getattr(
                getattr(bal, "provenance", None), "value", None
            )
            if bal
            else None,
        }
    except Exception as exc:
        log.info(
            "fetch_provider_status(%s) unavailable: %s",
            provider,
            type(exc).__name__,
        )
        return None
