"""Confirmed-credit gates for commercial providers.

UNKNOWN / MANUAL_CHECK_REQUIRED ≠ free. No auto-purchase.
"""
from __future__ import annotations

import os
from typing import Any


CONFIRMED_SOURCES = frozenset({"PROVIDER_API", "OPERATOR_ALLOWANCE", "LOCAL_UNLIMITED"})
UNKNOWN_SOURCES = frozenset({"UNKNOWN", "MANUAL_CHECK_REQUIRED"})


def _truthy(name: str, default: str = "false") -> bool:
    return (os.getenv(name, default) or default).strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def require_confirmed_credit() -> bool:
    return _truthy("ADK_REQUIRE_CONFIRMED_CREDIT", "true")


def allow_unknown_credit() -> bool:
    return _truthy("ADK_ALLOW_UNKNOWN_CREDIT", "false")


def max_unapproved_spend_usd() -> float:
    try:
        return float(os.getenv("ADK_MAX_UNAPPROVED_SPEND_USD", "0") or 0)
    except ValueError:
        return 0.0


def auto_topup_enabled() -> bool:
    # Always treated as false at bootstrap; double-check here
    return False


def has_confirmed_commercial_capacity(row: Any) -> bool:
    """True when operator/API confirms usable free/paid capacity.

    Confirmed means balance_source in {PROVIDER_API, OPERATOR_ALLOWANCE}
    AND remaining allowance > 0 (or credit_balance > 0 for PROVIDER_API).
    """
    if row is None:
        return False
    src = (getattr(row, "balance_source", None) or "").strip()
    if src not in {"PROVIDER_API", "OPERATOR_ALLOWANCE"}:
        return False
    remaining = getattr(row, "free_allowance_remaining", None)
    balance = getattr(row, "credit_balance", None)
    if remaining is not None and float(remaining) > 0:
        return True
    if balance is not None and float(balance) > 0:
        return True
    return False


def commercial_allowed(row: Any, *, provider: str) -> tuple[bool, str | None]:
    """Gate commercial use under require_confirmed / allow_unknown / paid flags."""
    if provider == "local":
        return True, None
    if row is None:
        return False, "not_discovered"
    src = (getattr(row, "balance_source", None) or "UNKNOWN").strip()
    if require_confirmed_credit() and src in UNKNOWN_SOURCES:
        if allow_unknown_credit():
            return True, None
        return False, "unknown_credit_blocked"
    if src in {"PROVIDER_API", "OPERATOR_ALLOWANCE"}:
        if not has_confirmed_commercial_capacity(row):
            # Confirmed source but exhausted
            paid_ok = (os.getenv(f"ADK_{provider.upper()}_ALLOW_PAID", "0") or "0").strip().lower() in {
                "1",
                "true",
                "yes",
                "on",
            }
            if paid_ok and max_unapproved_spend_usd() > 0:
                # Still require explicit paid + spend ceiling; without live wallet
                # we refuse rather than invent capacity
                return False, "confirmed_allowance_exhausted_no_wallet"
            return False, "confirmed_allowance_exhausted"
        return True, None
    if allow_unknown_credit():
        return True, None
    return False, "credit_not_confirmed"
