"""Evidence-driven automation — provenance, stale, conflicts, bounded cycle."""
from __future__ import annotations

import pytest
from httpx import AsyncClient

from services.evidence_automation import (
    EvidenceAutomationService,
    EvalOutcome,
    code_sha256,
)


GOOD = '''from typing import Any

def add(a: int, b: int) -> Any:
    """Add two integers."""
    return a + b
'''

BAD_EVAL = '''def bad(x):
    return eval(x)
'''


@pytest.mark.asyncio
async def test_code_sha_stable() -> None:
    assert code_sha256("a") == code_sha256("a")
    assert code_sha256("a") != code_sha256("b")


@pytest.mark.asyncio
async def test_evaluate_and_persist(client: AsyncClient) -> None:
    r = await client.post(
        "/api/v1/pipeline/evidence/evaluate",
        json={"code": GOOD, "language": "python", "persist": True},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["code_sha256"] == code_sha256(GOOD)
    assert body["evidence_id"]
    assert body["syntax_valid"] is True
    assert "latency_ms" in body
    assert "tokens_estimated" in body


@pytest.mark.asyncio
async def test_stale_review_detection(client: AsyncClient) -> None:
    r1 = await client.post(
        "/api/v1/pipeline/evidence/evaluate",
        json={"code": GOOD, "language": "python", "persist": True},
    )
    eid = r1.json()["evidence_id"]
    stale = await client.post(
        "/api/v1/pipeline/evidence/stale-check",
        json={"evidence_id": eid, "code": GOOD + "\n# changed\n"},
    )
    assert stale.status_code == 200
    j = stale.json()
    assert j["stale"] is True
    assert "stale_review" in j["flags"]
    assert j["evidence_sha256"] != j["current_sha256"]


@pytest.mark.asyncio
async def test_missing_evidence_flag(client: AsyncClient) -> None:
    r = await client.post(
        "/api/v1/pipeline/evidence/stale-check",
        json={"evidence_id": "00000000-0000-0000-0000-000000000000", "code": GOOD},
    )
    assert r.status_code == 200
    assert r.json()["missing_evidence"] is True


@pytest.mark.asyncio
async def test_conflict_detection_unit() -> None:
    svc = EvidenceAutomationService(sandbox_url=None)
    review = EvalOutcome(
        code_sha256="aaa",
        syntax_valid=True,
        ontology_passed=True,
        passed=True,
        feedback="ok",
        summary="ok",
        latency_ms=1,
        tokens_estimated=1,
    )
    execution = EvalOutcome(
        code_sha256="aaa",
        syntax_valid=False,
        ontology_passed=False,
        passed=False,
        feedback="fail",
        summary="fail",
        latency_ms=1,
        tokens_estimated=1,
    )
    flags = svc.detect_conflicts(review=review, execution=execution)
    assert "conflict_execution" in flags


@pytest.mark.asyncio
async def test_bounded_cycle_local(client: AsyncClient) -> None:
    r = await client.post(
        "/api/v1/pipeline/evidence/cycle",
        json={"code": BAD_EVAL, "language": "python", "max_iterations": 2},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert "metrics" in body
    assert body["metrics"]["tokens_estimated_total"] >= 0
    assert body["metrics"]["latency_ms_total"] >= 0
    final = body.get("final_code") or ""
    assert "blocked_eval(" in final or "eval(" not in final
    assert body["corrections"] >= 1 or body["success"] is True
    assert isinstance(body["history"], list)
    assert body["execution_evidence_id"]


@pytest.mark.asyncio
async def test_sandbox_isolation_still_fail_closed() -> None:
    svc = EvidenceAutomationService(sandbox_url=None)
    out = await svc.evaluate_local("const x: any = 1;", "typescript")
    assert out.syntax_valid is False
    assert any("sandbox" in e or e for e in out.syntax_errors)
