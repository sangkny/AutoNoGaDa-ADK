"""Golden-label review_accuracy — scores only with offline pack."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from httpx import AsyncClient

from services.evidence_automation import EvidenceAutomationService, EvalOutcome
from services.golden_review_accuracy import (
    load_golden_pack,
    measure_review_accuracy,
    score_case,
)

PACK = Path(__file__).resolve().parents[1] / "fixtures" / "golden_review_labels_v1.json"


def test_golden_pack_loads() -> None:
    pack = load_golden_pack(PACK)
    assert pack is not None
    assert pack["pack_id"] == "golden_review_labels_v1"
    assert len(pack["cases"]) >= 30


def test_score_case_mismatch_reasons() -> None:
    outcome = EvalOutcome(
        code_sha256="x",
        syntax_valid=True,
        ontology_passed=True,
        passed=True,
        feedback="ok",
        summary="ok",
        latency_ms=1,
        tokens_estimated=1,
        flags=[],
    )
    scored = score_case(
        {
            "id": "deny",
            "expect_passed": False,
            "expect_flags_any": ["local_policy_deny"],
            "expect_flags_none": [],
        },
        outcome,
    )
    assert scored.correct is False
    assert scored.mismatch_reasons


@pytest.mark.asyncio
async def test_measure_accuracy_with_pack() -> None:
    svc = EvidenceAutomationService(sandbox_url=None)
    out = await measure_review_accuracy(svc, pack_path=PACK, sandbox_available=False)
    assert out["pack_missing"] is False
    assert out["labeled_cases"] >= 4
    assert out["review_accuracy"] is not None
    assert 0.0 <= out["review_accuracy"] <= 1.0
    assert out["correct_cases"] <= out["labeled_cases"]
    assert out["review_accuracy"] == round(
        out["correct_cases"] / out["labeled_cases"], 4,
    )


@pytest.mark.asyncio
async def test_measure_accuracy_missing_pack_is_null(tmp_path: Path) -> None:
    svc = EvidenceAutomationService(sandbox_url=None)
    missing = tmp_path / "nope.json"
    out = await measure_review_accuracy(svc, pack_path=missing)
    assert out["pack_missing"] is True
    assert out["review_accuracy"] is None
    assert out["labeled_cases"] == 0


@pytest.mark.asyncio
async def test_accuracy_endpoint(client: AsyncClient) -> None:
    r = await client.get("/api/v1/pipeline/evidence/accuracy")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["pack_missing"] is False
    assert body["pack_id"] == "golden_review_labels_v1"
    assert body["review_accuracy"] is not None
    assert body["labeled_cases"] >= 4
    # Pack file must remain valid JSON for CI_LOCAL
    assert json.loads(PACK.read_text(encoding="utf-8"))["cases"]
