"""Credit-aware multi-provider platform unit tests (no live paid calls)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from services.llm_platform.errors import ProviderErrorKind, classify_provider_error
from services.llm_platform.policies import RoutingPolicy, LOCAL_E4B_MODEL
from services.llm_platform.router import CreditAwareRouter, RouteCandidate
from services.llm_platform import status_store
from services.llm_platform.deferred import enqueue_job, job_as_dict
from services.review_static import reconcile_dual_verdicts


def test_classify_rate_limit_and_retry_after() -> None:
    c = classify_provider_error("Error 429 Too Many Requests retry-after=12")
    assert c.kind == ProviderErrorKind.RATE_LIMIT
    assert c.retry_after_s == 12


def test_classify_auth_credit_quota_spend_outage() -> None:
    assert classify_provider_error("401 invalid api key").kind == ProviderErrorKind.AUTH
    assert (
        classify_provider_error("402 insufficient_quota billing")
        .kind
        == ProviderErrorKind.CREDIT_EXHAUSTED
    )
    assert (
        classify_provider_error("resource_exhausted daily quota")
        .kind
        == ProviderErrorKind.DAILY_QUOTA
    )
    assert (
        classify_provider_error("spending limit / spend cap reached")
        .kind
        == ProviderErrorKind.SPEND_CAP
    )
    assert classify_provider_error("503 unavailable").kind == ProviderErrorKind.OUTAGE


def test_unknown_balance_is_not_free() -> None:
    from services.llm_platform.discovery import discovery_as_dict, ProviderDiscovery

    d = ProviderDiscovery(
        provider="openai",
        configured=True,
        credential_present=True,
        credential_ok=True,
        balance_source="MANUAL_CHECK_REQUIRED",
    )
    assert discovery_as_dict(d)["unknown_balance_is_not_free"] is True
    assert discovery_as_dict(d)["credit_balance"] is None


def test_classify_does_not_invent_retry() -> None:
    c = classify_provider_error("mystery failure")
    assert c.kind == ProviderErrorKind.UNKNOWN
    assert c.retry_after_s is None


def test_local_e4b_constant_no_a4b() -> None:
    assert "e4b" in LOCAL_E4B_MODEL.lower()
    assert "a4b" not in LOCAL_E4B_MODEL.lower()


def test_credit_first_ranks_local_first() -> None:
    r = CreditAwareRouter(policy=RoutingPolicy.CREDIT_FIRST)
    assert r._rank(["openai", "local", "google"])[0] == "local"


def test_quality_first_ranks_openai_above_local() -> None:
    r = CreditAwareRouter(policy=RoutingPolicy.QUALITY_FIRST)
    ranked = r._rank(["local", "openai", "google"])
    assert ranked[0] == "openai"


def test_fail_closed_dual_still_required_for_pass() -> None:
    v, unavail, note = reconcile_dual_verdicts("PASS", None)
    assert v is None and unavail and "dual agree" in unavail


@pytest.mark.asyncio
async def test_status_store_failure_sets_cooldown_without_fabricated_reset() -> None:
    db = MagicMock()
    row = SimpleNamespace(
        provider="openai",
        status="available",
        consecutive_failures=0,
        next_retry_at=None,
        reset_source=None,
        blocked_reason=None,
        error_kind=None,
        last_error=None,
        billing_restricted=True,
        free_allowance_remaining=5.0,
    )

    async def _get(_cls, key):
        return row if key == "openai" else None

    db.get = AsyncMock(side_effect=_get)
    db.add = MagicMock()
    db.flush = AsyncMock()

    from services.llm_platform.errors import ClassifiedError

    await status_store.record_failure(
        db,
        "openai",
        ClassifiedError(ProviderErrorKind.RATE_LIMIT, "429", retry_after_s=None),
        circuit_threshold=1,
    )
    assert row.status == "cooldown"
    assert row.reset_source == "circuit_breaker_default"
    assert row.next_retry_at is not None

    # credit exhaustion without retry-after → no invented reset
    row.consecutive_failures = 0
    await status_store.record_failure(
        db,
        "openai",
        ClassifiedError(ProviderErrorKind.CREDIT_EXHAUSTED, "no credits"),
    )
    assert row.status == "blocked"
    assert row.next_retry_at is None
    assert row.reset_source == "none"


@pytest.mark.asyncio
async def test_candidates_local_only_ignores_external() -> None:
    db = MagicMock()
    db.get = AsyncMock(return_value=None)
    db.add = MagicMock()
    db.flush = AsyncMock()

    async def _list(_db):
        return []

    with patch(
        "services.llm_platform.status_store.list_statuses",
        new=AsyncMock(return_value=[]),
    ), patch.object(
        CreditAwareRouter,
        "refresh_discovery",
        new=AsyncMock(return_value=[]),
    ):
        # after refresh still empty → local appended for non-LOCAL policies;
        # LOCAL_ONLY forces local
        router = CreditAwareRouter(
            policy=RoutingPolicy.LOCAL_ONLY, allow_external=True
        )
        # force rows path: mock list returning nothing then LOCAL_ONLY branch
        with patch(
            "services.llm_platform.status_store.list_statuses",
            new=AsyncMock(
                return_value=[
                    SimpleNamespace(
                        provider="local",
                        status="available",
                        billing_restricted=False,
                        free_allowance_remaining=None,
                        next_retry_at=None,
                    ),
                    SimpleNamespace(
                        provider="openai",
                        status="available",
                        billing_restricted=True,
                        free_allowance_remaining=10.0,
                        next_retry_at=None,
                    ),
                ]
            ),
        ):
            cands = await router.candidates(db)
    assert [c.provider for c in cands] == ["local"]


@pytest.mark.asyncio
async def test_enqueue_deferred_job_binds_sha() -> None:
    from services.evidence_automation import code_sha256

    code = "def add(a: int, b: int) -> int:\n    return a + b\n"
    captured: dict = {}

    class _DB:
        def add(self, obj):
            captured["job"] = obj

        async def flush(self):
            return None

    job = await enqueue_job(
        _DB(),  # type: ignore[arg-type]
        job_type="review",
        code=code,
        blocked_reason="daily_quota",
    )
    assert job.code_sha256 == code_sha256(code)
    assert job.status == "deferred"
    d = job_as_dict(job)
    assert d["blocked_reason"] == "daily_quota"


@pytest.mark.asyncio
async def test_router_falls_back_after_external_failure() -> None:
    from services.llm_platform.chat_adapter import ChatOutcome

    db = MagicMock()
    db.flush = AsyncMock()
    db.get = AsyncMock(return_value=None)
    db.add = MagicMock()

    router = CreditAwareRouter(
        policy=RoutingPolicy.CREDIT_FIRST, allow_external=True, max_retries=0
    )

    async def _cands(_db):
        return [
            RouteCandidate("openai", "gpt-4o-mini", "CREDIT_FIRST"),
            RouteCandidate("local", LOCAL_E4B_MODEL, "CREDIT_FIRST"),
        ]

    router.candidates = _cands  # type: ignore[method-assign]

    async def _chat(provider, **kwargs):
        if provider == "openai":
            raise RuntimeError("429 rate limit retry-after=1")
        return ChatOutcome(
            content="ok\nVERDICT: PASS\n",
            model=LOCAL_E4B_MODEL,
            provider="local",
            input_tokens=10,
            output_tokens=5,
            latency_ms=12,
        )

    with patch(
        "services.llm_platform.router.chat_via_provider", new=_chat
    ), patch(
        "services.llm_platform.status_store.record_failure", new=AsyncMock()
    ), patch(
        "services.llm_platform.status_store.record_success", new=AsyncMock()
    ), patch(
        "services.llm_platform.status_store.consume_free_allowance", new=AsyncMock()
    ):
        res = await router.chat(db, system="s", user="u")
    assert res.ok is True
    assert res.provider == "local"
    assert any(a.get("ok") is False for a in res.attempts)
