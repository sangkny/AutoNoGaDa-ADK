"""Bounded review→fix→re-review (mocked LLM) + hash / functional checks."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from agents.base import AgentResult, AgentStatus, AgentType
from agents.reviewer import ReviewResult
from services.evidence_automation import code_sha256, normalize_source_for_hash
from services.pipeline_runner import PipelineRunner
from services.polyglot_executor import extract_fenced_code
from services.review_static import sanitize_code_for_llm_review

GOOD = """def add(a: int, b: int) -> int:
    return a + b
"""

BAD_SUB = """def add(a: int, b: int) -> int:
    return a - b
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


def test_hash_consistent_after_crlf_and_fence() -> None:
    crlf = GOOD.replace("\n", "\r\n")
    assert code_sha256(crlf) == code_sha256(GOOD)
    fenced = f"```python\n{GOOD}```\n"
    extracted = extract_fenced_code(fenced, "python")
    assert code_sha256(extracted) == code_sha256(normalize_source_for_hash(GOOD))


def test_functional_add_correctness() -> None:
    ns: dict = {}
    exec(GOOD, ns, ns)  # noqa: S102 — fixture-only
    assert ns["add"](2, 3) == 5
    assert ns["add"](-1, 1) == 0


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
    assert out["stop_reason"] == "passed"
    assert out["final_code_sha256"] == code_sha256(GOOD)
    assert out["model"] == "google/gemma-4-e4b"


@pytest.mark.asyncio
async def test_correct_stops_on_verifier_unavailable() -> None:
    runner = PipelineRunner()
    # Empty llm_review → LLM_UNAVAILABLE via assess path
    agent = _review_agent("", passed=True)
    calls = {"n": 0}

    async def _fix(*_a, **_k):
        calls["n"] += 1
        return {"fixed_code": GOOD, "error": None}

    runner.fix_code = _fix  # type: ignore[method-assign]
    out = await runner.correct_until_pass(
        GOOD, max_retries=2, reviewer_agent=agent
    )
    assert out["success"] is False
    assert out["stop_reason"] == "verifier_unavailable"
    assert calls["n"] == 0
    assert out["fixes"] == 0


@pytest.mark.asyncio
async def test_correct_stops_on_repeated_code() -> None:
    runner = PipelineRunner()
    agent = _review_agent("bad\nVERDICT: FAIL\n", passed=False)

    async def _fix(*_a, **_k):
        return {"fixed_code": GOOD, "error": None}  # same as input → repeated

    runner.fix_code = _fix  # type: ignore[method-assign]
    out = await runner.correct_until_pass(
        GOOD, max_retries=2, reviewer_agent=agent
    )
    assert out["success"] is False
    assert out["stop_reason"] == "repeated_code"


@pytest.mark.asyncio
async def test_correct_fail_fix_pass() -> None:
    """FAIL → FIX → PASS with SHA change and functional check."""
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
        return {
            "fixed_code": f"```python\n{GOOD}```\n",
            "error": None,
        }

    runner.fix_code = _fix  # type: ignore[method-assign]
    out = await runner.correct_until_pass(
        BAD_SUB, max_retries=2, reviewer_agent=agent
    )
    assert out["success"] is True
    assert out["reviews"] == 2
    assert out["fixes"] == 1
    assert out["stop_reason"] == "passed"
    assert out["initial_code_sha256"] == code_sha256(BAD_SUB)
    assert out["final_code_sha256"] == code_sha256(GOOD)
    assert out["final_code_sha256"] != out["initial_code_sha256"]
    ns: dict = {}
    exec(out["final_code"], ns, ns)  # noqa: S102
    assert ns["add"](10, 5) == 15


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
    assert out["stop_reason"] == "max_retries"
    assert out["final_code_sha256"] != out["initial_code_sha256"]


@pytest.mark.asyncio
async def test_e4b_policy_rejects_a4b_override() -> None:
    from types import SimpleNamespace

    settings = SimpleNamespace(review_model="google/gemma-4-26b-a4b")
    assert PipelineRunner._resolve_review_model(settings) == "google/gemma-4-e4b"
