"""Regression: dual verdict reconcile, trailing text, timeout, budget, hash, correction."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from agents.base import AgentResult, AgentStatus, AgentType
from agents.reviewer import ReviewResult
from services.evidence_automation import code_sha256
from services.pipeline_runner import PipelineRunner
from services.review_static import (
    parse_json_verdict,
    parse_llm_verdict,
    reconcile_dual_verdicts,
)


GOOD = """def add(a: int, b: int) -> int:
    return a + b
"""

BAD = """def add(a: int, b: int) -> int:
    return a - b
"""


def _review_agent(llm_review: str, *, passed: bool = True) -> MagicMock:
    ar = AgentResult(
        agent_type=AgentType.REVIEWER,
        task_id="t",
        status=AgentStatus.COMPLETED,
        output=ReviewResult(
            passed=passed,
            feedback="ok" if passed else "fix me",
            llm_review=llm_review,
        ),
        model_used="google/gemma-4-e4b",
    )
    agent = MagicMock()
    agent.run = AsyncMock(return_value=ar)
    provider = MagicMock()
    provider.get_model = MagicMock(return_value="google/gemma-4-e4b")
    llm = MagicMock()
    llm._provider = provider
    llm.chat = AsyncMock()
    agent.llm = llm
    return agent


# ── dual reconcile / JSON parse ─────────────────────────────────────


def test_parse_json_verdict_strict() -> None:
    assert parse_json_verdict('{"verdict":"PASS","feedback":"ok"}') == "PASS"
    assert parse_json_verdict('{"verdict":"FAIL","feedback":"bad"}') == "FAIL"
    assert parse_json_verdict('{"verdict":"PASS","feedback":"ok","extra":1}') is None
    assert parse_json_verdict('{"verdict":"MAYBE"}') is None
    assert parse_json_verdict("not json") is None
    assert parse_json_verdict('[{"verdict":"PASS"}]') is None


def test_trailing_text_still_rejected() -> None:
    assert parse_llm_verdict("notes\nVERDICT: PASS (all good)\n") is None
    assert parse_llm_verdict("notes\nVERDICT: PASS\n") == "PASS"


def test_reconcile_conflicting_verdicts() -> None:
    v, unavail, note = reconcile_dual_verdicts("PASS", "FAIL")
    assert v is None
    assert unavail is not None and unavail.startswith("LLM_UNAVAILABLE:")
    assert "conflict" in note


def test_reconcile_agree_and_single() -> None:
    v, unavail, note = reconcile_dual_verdicts("PASS", "PASS")
    assert v == "PASS" and unavail is None and note == "dual_agree"
    v, unavail, note = reconcile_dual_verdicts("FAIL", None)
    assert v == "FAIL" and note == "text_only_fail"
    v, unavail, note = reconcile_dual_verdicts(None, "FAIL")
    assert v == "FAIL" and note == "json_schema_only_fail"
    # Single-mode PASS is rejected to avoid false acceptance
    v, unavail, note = reconcile_dual_verdicts("PASS", None)
    assert v is None and unavail and "dual agree" in unavail
    assert note == "text_only_pass_rejected"
    v, unavail, note = reconcile_dual_verdicts(None, "PASS")
    assert v is None and note == "json_only_pass_rejected"
    v, unavail, note = reconcile_dual_verdicts(None, None, text_error="empty")
    assert v is None and unavail and "LLM_UNAVAILABLE" in unavail


# ── expected hash / timeout / budget / successful correction ────────


@pytest.mark.asyncio
async def test_review_rejects_expected_sha_mismatch() -> None:
    runner = PipelineRunner()
    out = await runner.review_code(
        GOOD,
        expected_sha256="0" * 64,
        reviewer_agent=_review_agent("VERDICT: PASS\n"),
    )
    assert out["passed"] is False
    assert out["feedback"].startswith("LLM_UNAVAILABLE:")
    assert "expected_sha256 mismatch" in out["feedback"]
    assert out["code_sha256"] == code_sha256(GOOD)


@pytest.mark.asyncio
async def test_correct_stops_on_hash_mismatch() -> None:
    runner = PipelineRunner()
    agent = _review_agent("notes\nVERDICT: PASS\n")

    async def _broken_review(*_a, **_k):
        return {
            "passed": True,
            "verdict": "PASS",
            "feedback": "ok",
            "llm_review": "VERDICT: PASS\n",
            "llm_used": True,
            "model": "google/gemma-4-e4b",
            "code_sha256": "deadbeef" * 8,
            "artifact_hash": "deadbeef" * 8,
            "tokens_estimated": 10,
            "static_errors": [],
        }

    runner.review_code = _broken_review  # type: ignore[method-assign]
    out = await runner.correct_until_pass(GOOD, max_retries=1, reviewer_agent=agent)
    assert out["success"] is False
    assert out["stop_reason"] == "hash_mismatch"


@pytest.mark.asyncio
async def test_correct_stops_on_hash_missing() -> None:
    runner = PipelineRunner()

    async def _no_hash(*_a, **_k):
        return {
            "passed": False,
            "verdict": "FAIL",
            "feedback": "x",
            "code_sha256": None,
            "artifact_hash": None,
            "tokens_estimated": 1,
            "static_errors": [],
        }

    runner.review_code = _no_hash  # type: ignore[method-assign]
    out = await runner.correct_until_pass(GOOD, max_retries=1)
    assert out["success"] is False
    assert out["stop_reason"] == "hash_missing"


@pytest.mark.asyncio
async def test_correct_timeout_budget() -> None:
    runner = PipelineRunner()
    agent = _review_agent("bad\nVERDICT: FAIL\n", passed=False)
    settings = SimpleNamespace(
        correct_max_latency_ms=1,  # force timeout on second budget check
        correct_max_tokens_estimated=50_000,
        correct_max_reviewer_tokens=50_000,
        correct_max_fixer_tokens=50_000,
        review_model="google/gemma-4-e4b",
    )

    async def _slow_review(*_a, **_k):
        import asyncio

        await asyncio.sleep(0.05)
        return {
            "passed": False,
            "verdict": "FAIL",
            "feedback": "fail",
            "llm_review": "VERDICT: FAIL\n",
            "llm_used": True,
            "model": "google/gemma-4-e4b",
            "code_sha256": code_sha256(GOOD),
            "artifact_hash": code_sha256(GOOD),
            "tokens_estimated": 10,
            "static_errors": [],
        }

    with patch("config.get_settings", return_value=settings):
        runner.review_code = _slow_review  # type: ignore[method-assign]
        out = await runner.correct_until_pass(
            GOOD, max_retries=2, reviewer_agent=agent
        )
    assert out["success"] is False
    assert out["stop_reason"] == "timeout"


@pytest.mark.asyncio
async def test_correct_reviewer_token_budget() -> None:
    runner = PipelineRunner()
    settings = SimpleNamespace(
        correct_max_latency_ms=180_000,
        correct_max_tokens_estimated=50_000,
        correct_max_reviewer_tokens=5,
        correct_max_fixer_tokens=50_000,
        review_model="google/gemma-4-e4b",
    )

    async def _pricey(*_a, **_k):
        return {
            "passed": False,
            "verdict": "FAIL",
            "feedback": "fail",
            "llm_review": "VERDICT: FAIL\n",
            "llm_used": True,
            "model": "google/gemma-4-e4b",
            "code_sha256": code_sha256(GOOD),
            "artifact_hash": code_sha256(GOOD),
            "tokens_estimated": 100,
            "static_errors": [],
        }

    with patch("config.get_settings", return_value=settings):
        runner.review_code = _pricey  # type: ignore[method-assign]
        out = await runner.correct_until_pass(GOOD, max_retries=2)
    assert out["success"] is False
    # After first review burns 100 tokens, next loop hits reviewer budget
    assert out["stop_reason"] in {"token_budget_reviewer", "token_budget"}
    assert out["tokens_reviewer_total"] >= 100


@pytest.mark.asyncio
async def test_successful_correction_fail_fix_pass() -> None:
    runner = PipelineRunner()
    results = [
        AgentResult(
            agent_type=AgentType.REVIEWER,
            task_id="t",
            status=AgentStatus.COMPLETED,
            output=ReviewResult(
                passed=False,
                feedback="wrong op",
                llm_review="wrong\nVERDICT: FAIL\n",
            ),
            model_used="google/gemma-4-e4b",
        ),
        AgentResult(
            agent_type=AgentType.REVIEWER,
            task_id="t",
            status=AgentStatus.COMPLETED,
            output=ReviewResult(
                passed=True,
                feedback="ok",
                llm_review="fixed\nVERDICT: PASS\n",
            ),
            model_used="google/gemma-4-e4b",
        ),
    ]
    agent = _review_agent("wrong\nVERDICT: FAIL\n", passed=False)
    state = {"i": 0}

    async def _run(*_a, **_k):
        i = state["i"]
        state["i"] += 1
        return results[min(i, 1)]

    agent.run = _run

    async def _fix(*_a, **_k):
        return {"fixed_code": f"```python\n{GOOD}```\n", "error": None}

    runner.fix_code = _fix  # type: ignore[method-assign]
    out = await runner.correct_until_pass(BAD, max_retries=2, reviewer_agent=agent)
    assert out["success"] is True
    assert out["stop_reason"] == "passed"
    assert out["final_code_sha256"] == code_sha256(GOOD)
    assert out["tokens_reviewer_total"] >= 0
    assert out["tokens_fixer_total"] >= 0


@pytest.mark.asyncio
async def test_dual_conflict_surfaces_unavailable() -> None:
    """Injected dual_review_code conflict → LLM_UNAVAILABLE (no PASS)."""
    from services.review_llm import DualReviewResult, ModeResult

    runner = PipelineRunner()
    dual = DualReviewResult(
        verdict=None,
        unavailable_reason="LLM_UNAVAILABLE: conflicting text/json_schema verdicts (PASS vs FAIL)",
        llm_review="[text]\nVERDICT: PASS\n\n[json_schema]\n{\"verdict\":\"FAIL\"}",
        feedback="LLM_UNAVAILABLE: conflicting text/json_schema verdicts (PASS vs FAIL)",
        llm_used=True,
        model="google/gemma-4-e4b",
        text=ModeResult("text", content="VERDICT: PASS\n", verdict="PASS"),
        json_mode=ModeResult(
            "json_schema",
            content='{"verdict":"FAIL","feedback":"x"}',
            verdict="FAIL",
        ),
        reconcile_note="dual_conflict",
        tokens_estimated=12,
        tokens_source="estimated",
    )
    with patch(
        "services.review_llm.dual_review_code",
        new=AsyncMock(return_value=dual),
    ):
        out = await runner.review_code(GOOD)  # live path (no reviewer_agent)
    assert out["passed"] is False
    assert out["feedback"].startswith("LLM_UNAVAILABLE:")
    assert "conflict" in out["feedback"].lower() or "conflicting" in out["feedback"]
    assert out["verdict_source"] == "dual_conflict"
