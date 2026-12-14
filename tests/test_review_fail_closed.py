"""Track B: fail-closed POST /pipeline/review (mocked LLM — no real calls)."""
from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient

from agents.base import AgentResult, AgentStatus, AgentType
from agents.reviewer import ReviewResult
from llm.base import ModelRole
from services.pipeline_runner import PipelineRunner
from services.review_static import (
    assess_llm_completion,
    parse_llm_verdict,
    resolve_tier_model,
    static_check,
)

ADD_SNIPPET = """def add(a, b):
    return a + b
"""

BROKEN_SNIPPET = """def add(a, b)
    return a + b
"""

PASS_REVIEW = "Looks fine.\nVERDICT: PASS\n"
FAIL_REVIEW = "Needs work.\nVERDICT: FAIL\n"


async def _dev_headers(client: AsyncClient) -> dict[str, str]:
    r = await client.post(
        "/api/v1/auth/token",
        data={"username": "developer", "password": "dev123"},
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _agent_ok(
    llm_review: str,
    feedback: str = "",
    passed: bool = True,
    *,
    finish_reason: str | None = None,
    from_reasoning_only: bool = False,
) -> AgentResult:
    out = ReviewResult(
        passed=passed,
        feedback=feedback or ("ok" if "PASS" in llm_review else "fail"),
        llm_review=llm_review,
    )
    if finish_reason is not None:
        out.finish_reason = finish_reason  # type: ignore[attr-defined]
    if from_reasoning_only:
        out.from_reasoning_only = True  # type: ignore[attr-defined]
    return AgentResult(
        agent_type=AgentType.REVIEWER,
        task_id="t-mock",
        status=AgentStatus.COMPLETED,
        output=out,
        model_used="google/gemma-4-26b-a4b",
    )


def _agent_fail(error: str) -> AgentResult:
    return AgentResult(
        agent_type=AgentType.REVIEWER,
        task_id="t-mock",
        status=AgentStatus.FAILED,
        output=None,
        error=error,
    )


def _mock_reviewer(run_result: AgentResult) -> MagicMock:
    agent = MagicMock()
    agent.run = AsyncMock(return_value=run_result)
    provider = MagicMock()
    provider.get_model = MagicMock(return_value="google/gemma-4-26b-a4b")
    llm = MagicMock()
    llm._provider = provider
    llm.get_model = MagicMock(return_value="google/gemma-4-26b-a4b")
    llm.chat = AsyncMock()
    agent.llm = llm
    return agent


# ── unit: static / verdict / tier ids ───────────────────────────────────────


def test_static_broken_syntax_reports_line_col() -> None:
    r = static_check(BROKEN_SNIPPET, "python")
    assert r.ok is False
    assert r.errors
    assert "SyntaxError" in r.errors[0]
    assert "line" in r.errors[0]


def test_static_non_python_skipped() -> None:
    r = static_check("fn main() {}", "rust")
    assert r.ok is True
    assert r.skipped is True
    assert "skipped" in r.skip_reason


def test_parse_llm_verdict_last_explicit_line_wins() -> None:
    assert parse_llm_verdict(PASS_REVIEW) == "PASS"
    assert parse_llm_verdict(FAIL_REVIEW) == "FAIL"
    assert parse_llm_verdict("") is None
    assert parse_llm_verdict("looks fine") is None
    # Instruction echo must not win over final FAIL
    echo = (
        "Please end with VERDICT: PASS or VERDICT: FAIL.\n"
        "Code is broken.\n"
        "VERDICT: FAIL\n"
    )
    assert parse_llm_verdict(echo) == "FAIL"
    # Last line wins when both appear as explicit lines
    both = "VERDICT: PASS\nnotes\nVERDICT: FAIL\n"
    assert parse_llm_verdict(both) == "FAIL"
    # Conditional reasoning sentence is NOT an explicit line
    assert (
        parse_llm_verdict(
            "If all criteria are met the verdict must be PASS. Checking criterion 2..."
        )
        is None
    )
    # Trailing text after PASS → no explicit line → no verdict
    trailing = "Looks good.\nVERDICT: PASS (all criteria met)\n"
    assert parse_llm_verdict(trailing) is None
    v_trail, err_trail = assess_llm_completion(trailing)
    assert v_trail is None
    assert err_trail and err_trail.startswith("LLM_UNAVAILABLE:")
    assert "no parsable VERDICT" in err_trail


def test_assess_reasoning_only_and_truncated() -> None:
    v, err = assess_llm_completion(
        "VERDICT: PASS\n", from_reasoning_only=True
    )
    assert v is None
    assert err and err.startswith("LLM_UNAVAILABLE:")
    v2, err2 = assess_llm_completion(
        "partial VERDICT: PA", finish_reason="length"
    )
    assert v2 is None
    assert err2 and "length" in err2


def test_tier_model_strings_resolve_to_lm_studio_ids() -> None:
    assert resolve_tier_model("HEAVY/gemma-4-26b-a4b") == "google/gemma-4-26b-a4b"
    assert resolve_tier_model("LOCAL_FAST/google/gemma-4-e4b") == "google/gemma-4-e4b"
    assert resolve_tier_model("CONSENSUS/gemma-4-26b-a4b") == "google/gemma-4-26b-a4b"
    from llm.providers.local import LocalProvider

    m = LocalProvider().model_map
    assert m[ModelRole.HEAVY].startswith("google/gemma-4-")
    assert m[ModelRole.FAST].startswith("google/gemma-4-")
    assert "/" in m[ModelRole.HEAVY]
    if not os.getenv("LOCAL_HEAVY_MODEL"):
        assert m[ModelRole.HEAVY] == "google/gemma-4-26b-a4b"
    if not os.getenv("LOCAL_FAST_MODEL"):
        assert m[ModelRole.FAST] == "google/gemma-4-e4b"


@pytest.mark.asyncio
async def test_review_broken_syntax_no_llm() -> None:
    runner = PipelineRunner()
    agent = _mock_reviewer(_agent_ok(PASS_REVIEW))
    out = await runner.review_code(
        BROKEN_SNIPPET, language="python", reviewer_agent=agent
    )
    assert out["passed"] is False
    assert out["verdict"] == "FAIL"
    assert out["llm_used"] is False
    assert out["static_errors"]
    agent.run.assert_not_awaited()


@pytest.mark.asyncio
async def test_review_good_llm_pass() -> None:
    runner = PipelineRunner()
    agent = _mock_reviewer(_agent_ok(PASS_REVIEW, feedback="타입 힌트 권장"))
    out = await runner.review_code(
        ADD_SNIPPET, language="python", reviewer_agent=agent
    )
    assert out["passed"] is True
    assert out["verdict"] == "PASS"
    assert out["llm_used"] is True
    assert "VERDICT" in out["llm_review"]
    assert out["model"] == "google/gemma-4-26b-a4b"
    agent.run.assert_awaited()


@pytest.mark.asyncio
async def test_review_good_llm_fail() -> None:
    runner = PipelineRunner()
    agent = _mock_reviewer(
        _agent_ok(FAIL_REVIEW, feedback="needs types", passed=False)
    )
    out = await runner.review_code(
        ADD_SNIPPET, language="python", reviewer_agent=agent
    )
    assert out["passed"] is False
    assert out["verdict"] == "FAIL"
    assert out["llm_used"] is True


@pytest.mark.asyncio
async def test_review_instruction_echo_final_fail() -> None:
    text = (
        "Follow the format and end with VERDICT: PASS or VERDICT: FAIL.\n"
        "The code is broken.\n"
        "VERDICT: FAIL\n"
    )
    runner = PipelineRunner()
    agent = _mock_reviewer(_agent_ok(text, feedback="broken", passed=False))
    out = await runner.review_code(
        ADD_SNIPPET, language="python", reviewer_agent=agent
    )
    assert out["passed"] is False
    assert out["verdict"] == "FAIL"


@pytest.mark.asyncio
async def test_review_conditional_no_final_line() -> None:
    text = (
        "If all criteria are met the verdict must be PASS. "
        "Checking criterion 2..."
    )
    runner = PipelineRunner()
    agent = _mock_reviewer(_agent_ok(text, feedback="thinking", passed=True))
    out = await runner.review_code(
        ADD_SNIPPET, language="python", reviewer_agent=agent
    )
    assert out["passed"] is False
    assert out["feedback"].startswith("LLM_UNAVAILABLE:")


@pytest.mark.asyncio
async def test_review_reasoning_only_fail_closed() -> None:
    runner = PipelineRunner()
    agent = _mock_reviewer(
        _agent_ok(
            "VERDICT: PASS\n",
            from_reasoning_only=True,
        )
    )
    out = await runner.review_code(
        ADD_SNIPPET, language="python", reviewer_agent=agent
    )
    assert out["passed"] is False
    assert out["feedback"].startswith("LLM_UNAVAILABLE:")
    assert "reasoning_content" in out["feedback"]


@pytest.mark.asyncio
async def test_review_finish_reason_length_fail_closed() -> None:
    runner = PipelineRunner()
    agent = _mock_reviewer(
        _agent_ok(
            "Still thinking about VERDICT: PASS mid-sentence",
            finish_reason="length",
        )
    )
    out = await runner.review_code(
        ADD_SNIPPET, language="python", reviewer_agent=agent
    )
    assert out["passed"] is False
    assert out["feedback"].startswith("LLM_UNAVAILABLE:")
    assert "length" in out["feedback"]


@pytest.mark.asyncio
async def test_review_pass_then_fail_last_wins() -> None:
    text = "Initial take.\nVERDICT: PASS\nMore notes.\nVERDICT: FAIL\n"
    runner = PipelineRunner()
    agent = _mock_reviewer(_agent_ok(text, feedback="final fail", passed=False))
    out = await runner.review_code(
        ADD_SNIPPET, language="python", reviewer_agent=agent
    )
    assert out["passed"] is False
    assert out["verdict"] == "FAIL"


@pytest.mark.asyncio
async def test_review_trailing_text_after_verdict_fail_closed() -> None:
    """VERDICT line with trailing words is not explicit → LLM_UNAVAILABLE."""
    text = "Looks good.\nVERDICT: PASS (all criteria met)\n"
    runner = PipelineRunner()
    agent = _mock_reviewer(_agent_ok(text, feedback="soft pass", passed=True))
    out = await runner.review_code(
        ADD_SNIPPET, language="python", reviewer_agent=agent
    )
    assert out["passed"] is False
    assert out["feedback"].startswith("LLM_UNAVAILABLE:")
    assert out["verdict"] == "FAIL"


@pytest.mark.asyncio
async def test_review_code_leaves_os_environ_unchanged() -> None:
    before = dict(os.environ)
    runner = PipelineRunner()
    agent = _mock_reviewer(_agent_ok(PASS_REVIEW))
    await runner.review_code(ADD_SNIPPET, language="python", reviewer_agent=agent)
    after = dict(os.environ)
    assert after == before


@pytest.mark.asyncio
async def test_review_llm_error() -> None:
    runner = PipelineRunner()
    agent = _mock_reviewer(_agent_fail("connection refused"))
    out = await runner.review_code(
        ADD_SNIPPET, language="python", reviewer_agent=agent
    )
    assert out["passed"] is False
    assert out["feedback"].startswith("LLM_UNAVAILABLE:")
    assert out["llm_used"] is False


@pytest.mark.asyncio
async def test_review_llm_timeout_exception() -> None:
    runner = PipelineRunner()
    agent = MagicMock()
    agent.run = AsyncMock(side_effect=TimeoutError("LLM timed out"))
    agent.llm = SimpleNamespace(
        get_model=lambda _role: "google/gemma-4-26b-a4b",
        chat=AsyncMock(),
        _provider=SimpleNamespace(
            get_model=lambda _role: "google/gemma-4-26b-a4b"
        ),
    )
    out = await runner.review_code(
        ADD_SNIPPET, language="python", reviewer_agent=agent
    )
    assert out["passed"] is False
    assert out["feedback"].startswith("LLM_UNAVAILABLE:")


@pytest.mark.asyncio
async def test_review_llm_empty() -> None:
    runner = PipelineRunner()
    agent = _mock_reviewer(_agent_ok("", feedback="vacuous", passed=True))
    out = await runner.review_code(
        ADD_SNIPPET, language="python", reviewer_agent=agent
    )
    assert out["passed"] is False
    assert out["feedback"].startswith("LLM_UNAVAILABLE:")
    assert out["llm_used"] is False


@pytest.mark.asyncio
async def test_review_llm_no_verdict() -> None:
    runner = PipelineRunner()
    agent = _mock_reviewer(
        _agent_ok("looks mostly fine", feedback="okish", passed=True)
    )
    out = await runner.review_code(
        ADD_SNIPPET, language="python", reviewer_agent=agent
    )
    assert out["passed"] is False
    assert out["feedback"].startswith("LLM_UNAVAILABLE:")
    assert out["llm_used"] is True


@pytest.mark.asyncio
async def test_http_review_broken_syntax(client: AsyncClient) -> None:
    headers = await _dev_headers(client)
    with patch("services.pipeline_runner.ReviewerAgent") as mock_cls:
        mock_cls.return_value = _mock_reviewer(_agent_ok(PASS_REVIEW))
        r = await client.post(
            "/api/v1/pipeline/review",
            json={"code": BROKEN_SNIPPET, "language": "python"},
            headers=headers,
        )
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["passed"] is False
    assert j["static_errors"]
    assert j["llm_used"] is False


@pytest.mark.asyncio
async def test_http_review_pass(client: AsyncClient) -> None:
    headers = await _dev_headers(client)
    with patch("services.pipeline_runner.ReviewerAgent") as mock_cls:
        mock_cls.return_value = _mock_reviewer(_agent_ok(PASS_REVIEW))
        r = await client.post(
            "/api/v1/pipeline/review",
            json={"code": ADD_SNIPPET, "language": "python"},
            headers=headers,
        )
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["passed"] is True
    assert j["verdict"] == "PASS"
    assert j["llm_used"] is True
    assert j["llm_review"]
