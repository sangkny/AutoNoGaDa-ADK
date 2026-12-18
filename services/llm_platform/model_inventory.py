"""Model status layers with explicit evidence / UNKNOWN provenance.

Layers (additive for SVG-PCT):
  discovered → listed by provider probe
  policy_eligible → ADK may select under current policy/credit gates
  loaded → resident / ready-to-serve when reliably known
  selected → selected_model
  inference_verified → successful inference observed for that model id

Never invents loaded or inference_verified from mere discovery.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

from services.llm_platform.credit_policy import commercial_allowed
from services.llm_platform.policies import LOCAL_E4B_MODEL
from services.llm_platform.resource_gate import e4b_model, is_a4b


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _truthy(name: str, default: str = "false") -> bool:
    return (os.getenv(name, default) or default).strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def policy_eligible_models(
    *,
    provider: str,
    discovered: list[str],
    balance_source: str | None,
    free_allowance_remaining: float | None,
    credit_balance: float | None,
) -> tuple[list[str], str]:
    """Return (ids, note). Commercial blocked when UNKNOWN credit."""
    if provider == "local":
        simple = e4b_model() or LOCAL_E4B_MODEL
        eligible = [m for m in discovered if m == simple or (
            "e4b" in m.lower() and not is_a4b(m)
        )]
        if simple not in eligible:
            eligible.insert(0, simple)
        # A4B never policy-eligible for default review path
        eligible = [m for m in eligible if not is_a4b(m)]
        return eligible, "local_review_e4b_only"

    row = type(
        "R",
        (),
        {
            "balance_source": balance_source or "UNKNOWN",
            "free_allowance_remaining": free_allowance_remaining,
            "credit_balance": credit_balance,
        },
    )()
    ok, reason = commercial_allowed(row, provider=provider)
    if not ok:
        return [], f"commercial_blocked:{reason}"
    if not _truthy("ADK_REVIEW_ALLOW_EXTERNAL", "false"):
        return [], "external_review_disabled"
    return list(discovered), "external_allowed_with_confirmed_credit"


def loaded_models_for_provider(
    *,
    provider: str,
    discovered: list[str],
) -> dict[str, Any]:
    if provider == "local":
        # LM Studio /v1/models lists models currently served — treat as loaded
        if discovered:
            return {
                "loaded_models": list(discovered),
                "loaded_models_status": "KNOWN",
                "loaded_models_provenance": "lm_studio_models_list",
            }
        return {
            "loaded_models": [],
            "loaded_models_status": "UNKNOWN",
            "loaded_models_provenance": "local_models_list_empty_or_unreachable",
        }
    # Remote APIs: discovery ≠ GPU/process load evidence
    return {
        "loaded_models": [],
        "loaded_models_status": "UNKNOWN",
        "loaded_models_provenance": "not_applicable_remote_api",
    }


def inference_verified_for_provider(
    *,
    provider: str,
    selected_model: str | None,
    last_success_at: datetime | None,
    last_success_model: str | None = None,
) -> dict[str, Any]:
    """Only mark verified when a concrete model id was observed succeeding."""
    if last_success_model:
        return {
            "inference_verified_models": [last_success_model],
            "inference_verified_status": "KNOWN",
            "inference_verified_provenance": "status_store_last_success_model",
            "inference_ok": True,
        }
    # last_success_at alone does not identify which model — stay UNKNOWN
    if last_success_at is not None:
        return {
            "inference_verified_models": [],
            "inference_verified_status": "UNKNOWN",
            "inference_verified_provenance": (
                "last_success_at_present_model_id_not_recorded"
            ),
            "inference_ok": None,
        }
    return {
        "inference_verified_models": [],
        "inference_verified_status": "UNKNOWN",
        "inference_verified_provenance": "no_inference_probe_this_session",
        "inference_ok": None,
    }


def enrich_discovery_dict(
    d: dict[str, Any],
    *,
    last_success_at: datetime | None = None,
    last_success_model: str | None = None,
) -> dict[str, Any]:
    provider = str(d.get("provider") or "")
    discovered = [str(m) for m in (d.get("models") or []) if m]
    eligible, eligible_note = policy_eligible_models(
        provider=provider,
        discovered=discovered,
        balance_source=d.get("balance_source"),
        free_allowance_remaining=d.get("free_allowance_remaining"),
        credit_balance=d.get("credit_balance"),
    )
    loaded = loaded_models_for_provider(provider=provider, discovered=discovered)
    inferred = inference_verified_for_provider(
        provider=provider,
        selected_model=d.get("selected_model"),
        last_success_at=last_success_at,
        last_success_model=last_success_model,
    )
    out = dict(d)
    out["discovered_models"] = discovered
    out["policy_eligible_models"] = eligible
    out["policy_eligible_note"] = eligible_note
    out["loaded_models"] = loaded["loaded_models"]
    out["loaded_models_status"] = loaded["loaded_models_status"]
    out["loaded_models_provenance"] = loaded["loaded_models_provenance"]
    out["inference_verified_models"] = inferred["inference_verified_models"]
    out["inference_verified_status"] = inferred["inference_verified_status"]
    out["inference_verified_provenance"] = inferred["inference_verified_provenance"]
    out["inference_ok"] = inferred["inference_ok"]
    # selected already on payload; echo for inventory consumers
    out.setdefault("selected_model", d.get("selected_model"))
    return out


def freshness_from_timestamp(
    observed_at: datetime | None,
    *,
    stale_after_s: int = 120,
) -> dict[str, Any]:
    if observed_at is None:
        return {
            "freshness": "UNKNOWN",
            "observed_at": None,
            "freshness_provenance": "timestamp_absent",
        }
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=timezone.utc)
    age = (_utcnow() - observed_at).total_seconds()
    fresh = "LIVE" if age <= stale_after_s else "STALE"
    return {
        "freshness": fresh,
        "observed_at": observed_at.isoformat(),
        "age_seconds": int(age),
        "freshness_provenance": "wall_clock_vs_observed_at",
        "stale_after_seconds": stale_after_s,
    }
