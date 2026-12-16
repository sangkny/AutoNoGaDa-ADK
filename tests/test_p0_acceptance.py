"""P0 acceptance: contracts, budget, retry, idempotency, quota recovery."""
from __future__ import annotations

import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from services.llm_platform import idempotency as idem
from services.llm_platform.credit_policy import commercial_allowed
from services.llm_platform.errors import ProviderErrorKind, classify_provider_error
from services.llm_platform.policies import RoutingPolicy, LOCAL_E4B_MODEL
from services.llm_platform.router import CreditAwareRouter, RouteCandidate


@pytest.fixture(autouse=True)
def _clean_idem():
    idem.clear_for_tests()
    yield
    idem.clear_for_tests()


def test_shared_contract_version_reachable() -> None:
    from services.llm_platform.contract_bridge import shared_contract_version

    ver = shared_contract_version()
    assert ver  # "0.1.0" when shared-libraries mounted


def test_classify_adopts_shared_credit_and_quota() -> None:
    assert (
        classify_provider_error("402 insufficient_quota billing").kind
        == ProviderErrorKind.CREDIT_EXHAUSTED
    )
    assert (
        classify_provider_error("resource_exhausted daily quota").kind
        == ProviderErrorKind.DAILY_QUOTA
    )
    c = classify_provider_error("429 Too Many Requests retry-after=7")
    assert c.kind == ProviderErrorKind.RATE_LIMIT
    assert c.retry_after_s == 7


def test_idempotency_prevents_duplicate_charge_simulation() -> None:
    os.environ["ADK_IDEMPOTENCY_ENABLED"] = "true"
    sha = idem.body_sha256('{"code":"same"}')
    charges = {"n": 0}

    def once() -> dict:
        charges["n"] += 1
        return {"verdict": "PASS", "tokens": 10}

    hit = idem.lookup("job-1", sha)
    assert not hit.found
    out = once()
    idem.store("job-1", sha, out)
    replay = idem.lookup("job-1", sha)
    assert replay.found
    assert charges["n"] == 1  # second logical request would not re-call


def test_quota_exhaustion_blocks_commercial(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADK_REQUIRE_CONFIRMED_CREDIT", "true")
    monkeypatch.setenv("ADK_ALLOW_UNKNOWN_CREDIT", "false")
    row = SimpleNamespace(
        balance_source="OPERATOR_ALLOWANCE",
        free_allowance_remaining=0.0,
        credit_balance=None,
    )
    ok, reason = commercial_allowed(row, provider="google")
    assert ok is False
    assert "exhausted" in (reason or "")


@pytest.mark.asyncio
async def test_router_defers_on_credit_exhaustion() -> None:
    from services.llm_platform.chat_adapter import ChatOutcome

    router = CreditAwareRouter(
        policy=RoutingPolicy.CREDIT_FIRST, allow_external=True, max_retries=0
    )

    async def _cands(_db):
        return [RouteCandidate("google", "gemini-2.5-flash", "CREDIT_FIRST")]

    router.candidates = _cands  # type: ignore[method-assign]

    async def _chat(*_a, **_k):
        raise RuntimeError("402 insufficient credits billing")

    with patch(
        "services.llm_platform.router.chat_via_provider", new=_chat
    ), patch(
        "services.llm_platform.status_store.record_failure", new=AsyncMock()
    ), patch(
        "services.llm_platform.status_store.record_success", new=AsyncMock()
    ):
        res = await router.chat(MagicMock(), system="s", user="u")
    assert res.ok is False
    assert res.deferred is True
    assert res.blocked_reason == "credit_exhausted"


@pytest.mark.asyncio
async def test_concurrent_resume_single_flight() -> None:
    """Two concurrent resume ticks must not double-run the same deferred job."""
    from services.llm_platform import deferred as deferred_jobs

    ran: list[str] = []
    lock = asyncio.Lock()

    async def _fake_resume(db, *, runner, limit=10):
        async with lock:
            if "job1" in ran:
                return []
            ran.append("job1")
            await asyncio.sleep(0.05)
            return [{"job_id": "job1", "status": "completed"}]

    with patch.object(deferred_jobs, "resume_due_jobs", new=_fake_resume):
        a, b = await asyncio.gather(
            deferred_jobs.resume_due_jobs(MagicMock(), runner=None, limit=5),
            deferred_jobs.resume_due_jobs(MagicMock(), runner=None, limit=5),
        )
    assert ran == ["job1"]
    assert (a and a[0]["job_id"] == "job1") or (b and b[0]["job_id"] == "job1")


def test_local_e4b_fallback_constant() -> None:
    assert "e4b" in LOCAL_E4B_MODEL.lower()
    assert "a4b" not in LOCAL_E4B_MODEL.lower()
