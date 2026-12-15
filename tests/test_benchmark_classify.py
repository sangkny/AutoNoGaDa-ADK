"""Unit tests for LLM-gate decision classification."""
from __future__ import annotations

from services.benchmark_classify import (
    classify_review_outcome,
    label_match,
    summarize_rows,
)


def test_classify_static_reject() -> None:
    d = classify_review_outcome(
        {"passed": False, "static_errors": ["SyntaxError"], "feedback": "x"}
    )
    assert d == "STATIC_REJECT"


def test_classify_unavailable() -> None:
    d = classify_review_outcome(
        {
            "passed": False,
            "static_errors": [],
            "feedback": "LLM_UNAVAILABLE: empty",
            "verdict": "FAIL",
        }
    )
    assert d == "UNAVAILABLE"


def test_classify_pass_fail_http() -> None:
    assert (
        classify_review_outcome(
            {"passed": True, "verdict": "PASS", "static_errors": [], "feedback": "ok"}
        )
        == "PASS"
    )
    assert (
        classify_review_outcome(
            {
                "passed": False,
                "verdict": "FAIL",
                "static_errors": [],
                "feedback": "needs types",
            }
        )
        == "FAIL"
    )
    assert classify_review_outcome(None, http_error=500) == "HTTP_ERROR"


def test_conditional_accuracy_excludes_unavailable() -> None:
    rows = [
        {
            "id": "a",
            "expect_passed": True,
            "decision": "PASS",
            "label_match": True,
            "latency_ms": 10,
            "tokens_estimated": 100,
        },
        {
            "id": "b",
            "expect_passed": True,
            "decision": "UNAVAILABLE",
            "label_match": None,
            "latency_ms": 11,
            "tokens_estimated": None,
        },
        {
            "id": "c",
            "expect_passed": False,
            "decision": "FAIL",
            "label_match": True,
            "latency_ms": 12,
            "tokens_estimated": 50,
        },
    ]
    for r in rows:
        r["label_match"] = label_match(r["expect_passed"], r["decision"])
    s = summarize_rows(rows)
    assert s["decisive_cases"] == 2
    assert s["decision_coverage"] == 0.6667
    assert s["conditional_accuracy"] == 1.0
    assert s["unavailable"] == 1
    assert s["tokens_estimated_sum"] == 150
    assert s["tokens_estimated_missing"] == 1
