"""Classify provider failures — never invent credit balances or reset times."""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any


class ProviderErrorKind(str, Enum):
    RATE_LIMIT = "rate_limit"  # temporary
    DAILY_QUOTA = "daily_quota"
    SPEND_CAP = "spend_cap"
    CREDIT_EXHAUSTED = "credit_exhausted"
    AUTH = "authentication"
    OUTAGE = "service_outage"
    TIMEOUT = "timeout"
    UNKNOWN = "unknown"


@dataclass
class ClassifiedError:
    kind: ProviderErrorKind
    message: str
    retry_after_s: int | None = None  # only when provider reported it
    http_status: int | None = None


_RATE_RE = re.compile(
    r"rate.?limit|too many requests|429|retry.?after",
    re.IGNORECASE,
)
_QUOTA_RE = re.compile(
    r"quota|daily.?limit|tokens.?per.?day|resource.?exhausted",
    re.IGNORECASE,
)
_SPEND_CAP_RE = re.compile(
    r"spend.?cap|spending.?limit|budget.?exceeded|max.?budget|cost.?limit",
    re.IGNORECASE,
)
_CREDIT_RE = re.compile(
    r"insufficient.?quota|billing|credit|payment.?required|402|balance",
    re.IGNORECASE,
)
_AUTH_RE = re.compile(
    r"unauthorized|invalid.?api.?key|authentication|401|403|permission",
    re.IGNORECASE,
)
_OUTAGE_RE = re.compile(
    r"unavailable|502|503|504|connection|timeout|timed.?out|dns|refused",
    re.IGNORECASE,
)
_RETRY_AFTER_RE = re.compile(r"retry[_ -]?after[=:\s]+(\d+)", re.IGNORECASE)


def classify_provider_error(
    exc: BaseException | str,
    *,
    http_status: int | None = None,
    headers: dict[str, Any] | None = None,
) -> ClassifiedError:
    """Map exceptions / messages to recovery-relevant kinds.

    Prefers shared-libraries ``llm.contracts.classify_provider_error`` (v0.1.0)
    when available; ADK kinds remain the public surface for routers/tests.
    ``retry_after_s`` is set only from explicit Retry-After / message digits —
    never invented.
    """
    msg = str(exc)
    status = http_status
    if status is None:
        for code in (429, 401, 403, 402, 500, 502, 503, 504):
            if str(code) in msg:
                status = code
                break

    retry_after: int | None = None
    if headers:
        raw = headers.get("retry-after") or headers.get("Retry-After")
        if raw is not None:
            try:
                retry_after = max(0, int(float(str(raw))))
            except (TypeError, ValueError):
                retry_after = None
    if retry_after is None:
        m = _RETRY_AFTER_RE.search(msg)
        if m:
            retry_after = int(m.group(1))

    # Adopt shared-libraries contract classification when importable
    try:
        from services.llm_platform.contract_bridge import (
            classify_via_shared,
            map_shared_error_class,
        )

        shared = classify_via_shared(msg, http_status=status, headers=headers)
        if shared is not None:
            kind_name = map_shared_error_class(shared.error_class.value)
            # spend_cap is ADK-specific — keep local heuristic when message matches
            if _SPEND_CAP_RE.search(msg):
                kind_name = ProviderErrorKind.SPEND_CAP.value
            kind = ProviderErrorKind(kind_name)
            # Prefer shared retryable=False → no invented retry; keep explicit retry_after
            if not shared.retryable and kind in {
                ProviderErrorKind.AUTH,
                ProviderErrorKind.CREDIT_EXHAUSTED,
            }:
                retry_after = None if kind == ProviderErrorKind.AUTH else retry_after
            return ClassifiedError(kind, msg, retry_after, status or shared.http_status)
    except Exception:
        pass

    if status == 429 or _RATE_RE.search(msg):
        # Prefer rate_limit over quota when 429 unless message clearly says daily quota
        if _QUOTA_RE.search(msg) and "rate" not in msg.lower():
            return ClassifiedError(
                ProviderErrorKind.DAILY_QUOTA, msg, retry_after, status
            )
        return ClassifiedError(ProviderErrorKind.RATE_LIMIT, msg, retry_after, status)
    if status in {401, 403} or _AUTH_RE.search(msg):
        return ClassifiedError(ProviderErrorKind.AUTH, msg, None, status)
    if _SPEND_CAP_RE.search(msg):
        return ClassifiedError(ProviderErrorKind.SPEND_CAP, msg, retry_after, status)
    if status == 402 or _CREDIT_RE.search(msg):
        return ClassifiedError(
            ProviderErrorKind.CREDIT_EXHAUSTED, msg, retry_after, status
        )
    if _QUOTA_RE.search(msg):
        return ClassifiedError(ProviderErrorKind.DAILY_QUOTA, msg, retry_after, status)
    if status in {502, 503, 504} or _OUTAGE_RE.search(msg):
        kind = (
            ProviderErrorKind.TIMEOUT
            if "timeout" in msg.lower() or "timed out" in msg.lower()
            else ProviderErrorKind.OUTAGE
        )
        return ClassifiedError(kind, msg, retry_after, status)
    return ClassifiedError(ProviderErrorKind.UNKNOWN, msg, retry_after, status)


def blocked_reason_for(kind: ProviderErrorKind) -> str:
    return {
        ProviderErrorKind.RATE_LIMIT: "temporary_rate_limit",
        ProviderErrorKind.DAILY_QUOTA: "daily_quota_exhausted",
        ProviderErrorKind.SPEND_CAP: "spend_cap_reached",
        ProviderErrorKind.CREDIT_EXHAUSTED: "credit_exhausted",
        ProviderErrorKind.AUTH: "authentication_error",
        ProviderErrorKind.OUTAGE: "service_outage",
        ProviderErrorKind.TIMEOUT: "timeout",
        ProviderErrorKind.UNKNOWN: "unknown_provider_error",
    }[kind]
