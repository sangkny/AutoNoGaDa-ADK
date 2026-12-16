"""Owner .env integration — aliases, credit gates, CSE, resource, idempotency.

Never asserts on secret values.
"""
from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from services.llm_platform.credit_policy import (
    commercial_allowed,
    has_confirmed_commercial_capacity,
)
from services.llm_platform.cse_quota import cse_status
from services.llm_platform.env_bootstrap import (
    EnvVarStatus,
    bootstrap_llm_env,
    resolve_google_gemini_keys,
)
from services.llm_platform import idempotency as idem
from services.llm_platform.policies import RoutingPolicy, LOCAL_E4B_MODEL
from services.llm_platform.resource_gate import decide_local_model, is_a4b
from services.llm_platform.router import CreditAwareRouter


@pytest.fixture(autouse=True)
def _clean_idem():
    idem.clear_for_tests()
    yield
    idem.clear_for_tests()


def test_google_gemini_identical_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_API_KEY", "same-test-token")
    monkeypatch.setenv("GEMINI_API_KEY", "same-test-token")
    key, conflicts, notes = resolve_google_gemini_keys()
    assert key == "same-test-token"
    assert conflicts == []
    assert any("ALIAS" in n or "identical" in n.lower() for n in notes)


def test_google_gemini_conflict_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_API_KEY", "token-a")
    monkeypatch.setenv("GEMINI_API_KEY", "token-b")
    key, conflicts, _ = resolve_google_gemini_keys()
    assert key is None
    assert conflicts


def test_gemini_fills_google(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "only-gemini")
    key, conflicts, notes = resolve_google_gemini_keys()
    assert key == "only-gemini"
    assert not conflicts
    assert os.environ.get("GOOGLE_API_KEY") == "only-gemini"


def test_local_llm_aliases_applied(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOCAL_LLM_BASE_URL", "http://example.local:1234/v1")
    monkeypatch.setenv("LOCAL_LLM_MODEL_SIMPLE", "google/gemma-4-e4b")
    monkeypatch.delenv("LOCAL_BASE_URL", raising=False)
    monkeypatch.delenv("LOCAL_FAST_MODEL", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    # Avoid loading real .env overrides for these keys
    with patch(
        "services.llm_platform.env_bootstrap._load_dotenv_silent",
        lambda: None,
    ):
        result = bootstrap_llm_env()
    assert result.ok
    assert os.environ.get("LOCAL_BASE_URL") == "http://example.local:1234/v1"
    assert os.environ.get("LOCAL_FAST_MODEL") == "google/gemma-4-e4b"
    statuses = {r.name: r.status for r in result.report}
    assert statuses.get("LOCAL_LLM_BASE_URL") == EnvVarStatus.ALIAS
    assert statuses.get("DEFAULT_TEMPERATURE") in {
        EnvVarStatus.UNUSED,
        EnvVarStatus.NOT_IMPLEMENTED,
    }


def test_auto_topup_forced_false(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADK_AUTO_TOPUP_ENABLED", "true")
    monkeypatch.setenv("ADK_LOG_API_KEYS", "true")
    with patch(
        "services.llm_platform.env_bootstrap._load_dotenv_silent",
        lambda: None,
    ):
        bootstrap_llm_env()
    assert os.environ.get("ADK_AUTO_TOPUP_ENABLED") == "false"
    assert os.environ.get("ADK_LOG_API_KEYS") == "false"


def test_resource_gate_blocks_a4b_without_auto_load(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LOCAL_LLM_MODEL_SIMPLE", "google/gemma-4-e4b")
    monkeypatch.setenv("LOCAL_LLM_MODEL_DEEP", "google/gemma-4-26b-a4b")
    monkeypatch.setenv("LOCAL_LLM_ENABLE_HEAVY", "true")
    monkeypatch.setenv("LOCAL_LLM_AUTO_LOAD_HEAVY", "false")
    monkeypatch.setenv("LOCAL_LLM_RESOURCE_CHECK", "true")
    with patch(
        "services.llm_platform.resource_gate._read_free_ram_mb", return_value=8192
    ), patch(
        "services.llm_platform.resource_gate._read_free_vram_mb", return_value=None
    ), patch(
        "services.llm_platform.resource_gate._lm_studio_loaded_ids",
        return_value=[],  # not already resident → must not new-load
    ):
        d = decide_local_model(want_heavy=True)
    assert not is_a4b(d.model)
    assert d.use_heavy is False
    assert "a4b" in d.reason or "blocked" in d.reason or "auto_load" in d.reason


def test_cse_quota_separate_from_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_SEARCH_API_KEY", "cse-key")
    monkeypatch.setenv("GOOGLE_SEARCH_ENGINE_ID", "engine")
    monkeypatch.setenv("ADK_GOOGLE_CSE_DAILY_LIMIT", "5")
    monkeypatch.setenv("ADK_GOOGLE_CSE_SPEND_CAP_USD", "0")
    st = cse_status()
    assert st.configured is True
    assert st.daily_limit == 5
    assert st.spend_cap_usd == 0.0


def test_idempotency_replay_and_conflict() -> None:
    os.environ["ADK_IDEMPOTENCY_ENABLED"] = "true"
    sha = idem.body_sha256('{"code":"x"}')
    idem.store("k1", sha, {"verdict": "PASS"})
    hit = idem.lookup("k1", sha)
    assert hit.found and hit.response and hit.response["verdict"] == "PASS"
    other = idem.body_sha256('{"code":"y"}')
    conflict = idem.lookup("k1", other)
    assert conflict.conflict is True


def test_confirmed_commercial_capacity() -> None:
    row = SimpleNamespace(
        balance_source="OPERATOR_ALLOWANCE",
        free_allowance_remaining=3.0,
        credit_balance=None,
    )
    assert has_confirmed_commercial_capacity(row) is True
    unknown = SimpleNamespace(
        balance_source="UNKNOWN",
        free_allowance_remaining=None,
        credit_balance=None,
    )
    assert has_confirmed_commercial_capacity(unknown) is False


def test_unknown_credit_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADK_REQUIRE_CONFIRMED_CREDIT", "true")
    monkeypatch.setenv("ADK_ALLOW_UNKNOWN_CREDIT", "false")
    row = SimpleNamespace(
        balance_source="MANUAL_CHECK_REQUIRED",
        free_allowance_remaining=None,
        credit_balance=None,
    )
    ok, reason = commercial_allowed(row, provider="google")
    assert ok is False
    assert reason == "unknown_credit_blocked"


@pytest.mark.asyncio
async def test_credit_first_prefers_confirmed_commercial() -> None:
    """Task 7: confirmed authorized commercial before local fallback."""
    router = CreditAwareRouter(
        policy=RoutingPolicy.CREDIT_FIRST, allow_external=True
    )
    rows = [
        SimpleNamespace(
            provider="local",
            status="available",
            billing_restricted=False,
            free_allowance_remaining=None,
            next_retry_at=None,
            balance_source="LOCAL_UNLIMITED",
            credit_balance=None,
        ),
        SimpleNamespace(
            provider="google",
            status="available",
            billing_restricted=True,
            free_allowance_remaining=20.0,
            next_retry_at=None,
            balance_source="OPERATOR_ALLOWANCE",
            credit_balance=None,
        ),
        SimpleNamespace(
            provider="openai",
            status="available",
            billing_restricted=True,
            free_allowance_remaining=None,
            next_retry_at=None,
            balance_source="UNKNOWN",
            credit_balance=None,
        ),
    ]
    with patch(
        "services.llm_platform.status_store.list_statuses",
        new=AsyncMock(return_value=rows),
    ), patch(
        "services.llm_platform.status_store.is_available", return_value=True
    ), patch.dict(
        os.environ,
        {
            "ADK_REQUIRE_CONFIRMED_CREDIT": "true",
            "ADK_ALLOW_UNKNOWN_CREDIT": "false",
        },
        clear=False,
    ):
        cands = await router.candidates(MagicMock())
    providers = [c.provider for c in cands]
    assert providers[0] == "google"
    assert "local" in providers
    assert "openai" not in providers  # UNKNOWN blocked


def test_credit_first_local_when_no_confirmed() -> None:
    r = CreditAwareRouter(policy=RoutingPolicy.CREDIT_FIRST)
    ranked = r._rank(["openai", "local", "google"], confirmed_commercial=[])
    assert ranked[0] == "local"


def test_local_e4b_constant() -> None:
    assert "e4b" in LOCAL_E4B_MODEL.lower()
    assert "a4b" not in LOCAL_E4B_MODEL.lower()
