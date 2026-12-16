"""Google Custom Search Engine quota — separate from Gemini LLM spend.

Never shares ADK_GOOGLE_* LLM free-allowance counters.
"""
from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass

log = logging.getLogger("services.llm_platform.cse_quota")


@dataclass
class CseStatus:
    configured: bool
    key_present: bool
    engine_id_present: bool
    daily_limit: int | None
    used_today: int
    remaining: int | None
    spend_cap_usd: float | None
    blocked: bool
    blocked_reason: str | None


# Process-local daily counter (persisted DB optional later)
_used_today: int = 0
_day_key: str = ""


def _today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def _reset_if_new_day() -> None:
    global _used_today, _day_key
    d = _today()
    if _day_key != d:
        _day_key = d
        _used_today = 0


def cse_daily_limit() -> int | None:
    raw = (os.getenv("ADK_GOOGLE_CSE_DAILY_LIMIT") or os.getenv("GOOGLE_CSE_DAILY_LIMIT") or "").strip()
    if not raw:
        return 100  # Google CSE free tier common default — documented as operator override
    try:
        return max(0, int(raw))
    except ValueError:
        return None


def cse_spend_cap_usd() -> float | None:
    raw = (os.getenv("ADK_GOOGLE_CSE_SPEND_CAP_USD") or "").strip()
    if not raw:
        return 0.0  # default: no paid CSE
    try:
        return float(raw)
    except ValueError:
        return 0.0


def cse_status() -> CseStatus:
    _reset_if_new_day()
    key = bool((os.getenv("GOOGLE_SEARCH_API_KEY") or "").strip())
    eng = bool((os.getenv("GOOGLE_SEARCH_ENGINE_ID") or "").strip())
    limit = cse_daily_limit()
    used = _used_today
    remaining = None if limit is None else max(0, limit - used)
    cap = cse_spend_cap_usd()
    blocked = False
    reason = None
    if not key or not eng:
        blocked = True
        reason = "cse_not_configured"
    elif remaining is not None and remaining <= 0:
        blocked = True
        reason = "cse_daily_quota_exhausted"
    elif cap is not None and cap <= 0:
        # paid CSE disabled by default
        pass
    return CseStatus(
        configured=key and eng,
        key_present=key,
        engine_id_present=eng,
        daily_limit=limit,
        used_today=used,
        remaining=remaining,
        spend_cap_usd=cap,
        blocked=blocked,
        blocked_reason=reason,
    )


def record_cse_call() -> CseStatus:
    """Increment CSE usage after a successful search call."""
    global _used_today
    _reset_if_new_day()
    st = cse_status()
    if st.blocked:
        return st
    _used_today += 1
    return cse_status()
