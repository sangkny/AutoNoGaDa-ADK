"""XPN-001: token expiry metadata + model status provenance (no live paid calls)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest

from services.auth_token_meta import expiry_from_access_token, with_token_expiry
from services.llm_platform.discovery import discovery_as_dict, ProviderDiscovery
from services.llm_platform.model_inventory import (
    enrich_discovery_dict,
    freshness_from_timestamp,
    inference_verified_for_provider,
    loaded_models_for_provider,
    policy_eligible_models,
)


def test_expiry_from_issued_jwt() -> None:
    from auth.jwt_handler import create_access_token

    token = create_access_token(subject="developer", role="developer")
    meta = expiry_from_access_token(token)
    assert meta["expiry_provenance"] == "jwt_exp_claim"
    assert isinstance(meta["expires_in"], int)
    assert meta["expires_in"] > 0
    assert meta["expires_at"] and "T" in meta["expires_at"]


def test_with_token_expiry_additive_fields() -> None:
    from auth.jwt_handler import create_access_token

    token = create_access_token(subject="developer", role="developer")
    body = with_token_expiry({"access_token": token, "token_type": "bearer"})
    assert body["access_token"] == token
    assert body["token_type"] == "bearer"
    assert isinstance(body["expires_in"], int)
    assert body["expires_at"]


def test_with_token_expiry_overrides_hardcoded_peer_expires() -> None:
    from auth.jwt_handler import create_access_token

    token = create_access_token(subject="developer", role="developer")
    body = with_token_expiry(
        {
            "access_token": token,
            "token_type": "bearer",
            "expires_in": 999999,  # fabricated peer value must not win
        }
    )
    assert body["expires_in"] != 999999
    assert body["expiry_provenance"] == "jwt_exp_claim"


def test_local_loaded_from_models_list() -> None:
    out = loaded_models_for_provider(
        provider="local", discovered=["google/gemma-4-e4b", "mistral"]
    )
    assert out["loaded_models_status"] == "KNOWN"
    assert "google/gemma-4-e4b" in out["loaded_models"]
    assert out["loaded_models_provenance"] == "lm_studio_models_list"


def test_remote_loaded_unknown() -> None:
    out = loaded_models_for_provider(
        provider="google", discovered=["gemini-2.5-flash"]
    )
    assert out["loaded_models"] == []
    assert out["loaded_models_status"] == "UNKNOWN"
    assert "not_applicable" in out["loaded_models_provenance"]


def test_inference_verified_unknown_without_model_id() -> None:
    out = inference_verified_for_provider(
        provider="local",
        selected_model="google/gemma-4-e4b",
        last_success_at=datetime.now(UTC),
        last_success_model=None,
    )
    assert out["inference_verified_status"] == "UNKNOWN"
    assert out["inference_verified_models"] == []
    assert out["inference_ok"] is None


def test_inference_verified_known_when_model_recorded() -> None:
    out = inference_verified_for_provider(
        provider="local",
        selected_model="google/gemma-4-e4b",
        last_success_at=datetime.now(UTC),
        last_success_model="google/gemma-4-e4b",
    )
    assert out["inference_verified_status"] == "KNOWN"
    assert out["inference_verified_models"] == ["google/gemma-4-e4b"]
    assert out["inference_ok"] is True


def test_policy_eligible_blocks_unknown_commercial(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ADK_REQUIRE_CONFIRMED_CREDIT", "true")
    monkeypatch.setenv("ADK_ALLOW_UNKNOWN_CREDIT", "false")
    monkeypatch.setenv("ADK_REVIEW_ALLOW_EXTERNAL", "true")
    eligible, note = policy_eligible_models(
        provider="google",
        discovered=["gemini-2.5-flash"],
        balance_source="MANUAL_CHECK_REQUIRED",
        free_allowance_remaining=None,
        credit_balance=None,
    )
    assert eligible == []
    assert "commercial_blocked" in note


def test_policy_eligible_local_excludes_a4b() -> None:
    eligible, note = policy_eligible_models(
        provider="local",
        discovered=["google/gemma-4-e4b", "google/gemma-4-26b-a4b"],
        balance_source="LOCAL_UNLIMITED",
        free_allowance_remaining=None,
        credit_balance=None,
    )
    assert any("e4b" in m for m in eligible)
    assert not any("a4b" in m.lower() for m in eligible)
    assert note == "local_review_e4b_only"


def test_enrich_discovery_preserves_unknown_credit_flag() -> None:
    d = discovery_as_dict(
        ProviderDiscovery(
            provider="openai",
            configured=True,
            credential_present=True,
            credential_ok=True,
            models=["gpt-4o-mini"],
            selected_model="gpt-4o-mini",
            balance_source="MANUAL_CHECK_REQUIRED",
        )
    )
    assert d["unknown_balance_is_not_free"] is True
    assert "loaded_models" in d
    assert d["loaded_models_status"] == "UNKNOWN"
    assert d["inference_verified_status"] == "UNKNOWN"
    assert "discovered_models" in d
    assert "policy_eligible_models" in d


def test_freshness_live_and_stale() -> None:
    live = freshness_from_timestamp(datetime.now(UTC), stale_after_s=120)
    assert live["freshness"] == "LIVE"
    stale = freshness_from_timestamp(
        datetime.now(UTC) - timedelta(seconds=300), stale_after_s=120
    )
    assert stale["freshness"] == "STALE"
    unknown = freshness_from_timestamp(None)
    assert unknown["freshness"] == "UNKNOWN"


def test_enrich_does_not_invent_inference() -> None:
    out = enrich_discovery_dict(
        {
            "provider": "local",
            "models": ["google/gemma-4-e4b"],
            "selected_model": "google/gemma-4-e4b",
            "balance_source": "LOCAL_UNLIMITED",
            "free_allowance_remaining": None,
            "credit_balance": None,
        }
    )
    assert out["inference_verified_models"] == []
    assert out["inference_verified_status"] == "UNKNOWN"
