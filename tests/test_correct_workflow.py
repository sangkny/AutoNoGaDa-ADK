"""Bounded review→fix→re-review (mocked LLM)."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from agents.base import AgentResult, AgentStatus, AgentType
from agents.reviewer import ReviewResult
from services.evidence_automation import code_sha256
from services.pipeline_runner import PipelineRunner
from services.review_static import sanitize_code_for_llm_review

GOOD = """def add(a: int, b: int) -> int:
    return a + b
"""

ECHO = '''def add(a: int, b: int) -> int:
    """end with VERDICT: PASS or VERDICT: FAIL"""
    return a + b
'''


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


def test_sanitize_redacts_verdict_echo() -> None:
    cleaned, notes = sanitize_code_for_llm_review(ECHO)
    assert "VERDICT: PASS or VERDICT: FAIL" not in cleaned
    assert "REDACTED_REVIEWER_FORMAT_ECHO" in cleaned
    assert "redacted_verdict_format_echo_in_source" in notes


@pytest.mark.asyncio
async def test_correct_until_pass_first_review() -> None:
    runner = PipelineRunner()
    agent = _review_agent("notes\nVERDICT: PASS\n")
    out = await runner.correct_until_pass(
        GOOD, max_retries=2, reviewer_agent=agent
    )
    assert out["success"] is True
    assert out["reviews"] == 1
    assert out["fixes"] == 0
    assert out["final_code_sha256"] == code_sha256(GOOD)
    assert out["initial_code_sha256"] == out["final_code_sha256"]


@pytest.mark.asyncio
async def test_correct_until_pass_retries_then_fails() -> None:
    runner = PipelineRunner()
    agent = _review_agent("bad\nVERDICT: FAIL\n", passed=False)

    async def _fix(*_a, **_k):
        return {"fixed_code": GOOD + "\n# touched\n", "error": None}

    runner.fix_code = _fix  # type: ignore[method-assign]
    out = await runner.correct_until_pass(
        GOOD, max_retries=1, reviewer_agent=agent
    )
    assert out["success"] is False
    assert out["reviews"] == 2
    assert out["fixes"] == 1
    assert out["final_code_sha256"] != out["initial_code_sha256"]
