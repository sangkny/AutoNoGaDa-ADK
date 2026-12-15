"""Classify LLM-gate review outcomes for frozen golden benchmarks.

Decisions are mutually exclusive. Missing measurements stay null — never coerced to 0.
"""
from __future__ import annotations

from typing import Any

# Decisive outcomes (count toward decision coverage / conditional accuracy)
DECISIVE = frozenset({"PASS", "FAIL", "STATIC_REJECT"})
# Non-decisive
NON_DECISIVE = frozenset({"UNAVAILABLE", "HTTP_ERROR"})


def classify_review_outcome(
    body: dict[str, Any] | None,
    *,
    http_error: int | None = None,
) -> str:
    """Return PASS | FAIL | UNAVAILABLE | HTTP_ERROR | STATIC_REJECT."""
    if http_error is not None or body is None:
        return "HTTP_ERROR"
    static_errors = body.get("static_errors") or []
    if static_errors:
        return "STATIC_REJECT"
    fb = str(body.get("feedback") or "")
    if fb.startswith("LLM_UNAVAILABLE:"):
        return "UNAVAILABLE"
    verdict = str(body.get("verdict") or "").upper()
    passed = bool(body.get("passed"))
    if passed and verdict == "PASS":
        return "PASS"
    if verdict == "FAIL" or (not passed and verdict in {"FAIL", ""}):
        # Explicit FAIL or fail-closed without UNAVAILABLE prefix
        if fb.startswith("LLM_UNAVAILABLE:"):
            return "UNAVAILABLE"
        return "FAIL"
    return "UNAVAILABLE"


def label_match(
    expect_passed: bool,
    decision: str,
) -> bool | None:
    """Return True/False when decisive; None when non-decisive (not scored conditionally)."""
    if decision in NON_DECISIVE:
        return None
    if decision == "PASS":
        return expect_passed is True
    # FAIL or STATIC_REJECT
    return expect_passed is False


def summarize_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    by_decision: dict[str, int] = {}
    for r in rows:
        d = r.get("decision") or "UNAVAILABLE"
        by_decision[d] = by_decision.get(d, 0) + 1

    decisive = [r for r in rows if r.get("decision") in DECISIVE]
    decisive_n = len(decisive)
    conditional_correct = sum(1 for r in decisive if r.get("label_match") is True)
    conditional_accuracy = (
        round(conditional_correct / decisive_n, 4) if decisive_n else None
    )
    decision_coverage = round(decisive_n / n, 4) if n else None

    fa = sum(
        1
        for r in decisive
        if r.get("expect_passed") is False and r.get("decision") == "PASS"
    )
    fr = sum(
        1
        for r in decisive
        if r.get("expect_passed") is True and r.get("decision") in {"FAIL", "STATIC_REJECT"}
    )

    latencies = [r["latency_ms"] for r in rows if r.get("latency_ms") is not None]
    token_vals = [
        r["tokens_estimated"]
        for r in rows
        if r.get("tokens_estimated") is not None
    ]
    token_missing = sum(1 for r in rows if r.get("tokens_estimated") is None)

    return {
        "labeled_cases": n,
        "by_decision": by_decision,
        "decision_coverage": decision_coverage,
        "decisive_cases": decisive_n,
        "conditional_correct": conditional_correct,
        "conditional_accuracy": conditional_accuracy,
        "false_acceptance": fa,
        "false_rejection": fr,
        "unavailable": by_decision.get("UNAVAILABLE", 0),
        "http_error": by_decision.get("HTTP_ERROR", 0),
        "static_reject": by_decision.get("STATIC_REJECT", 0),
        "latency_ms_mean": int(sum(latencies) / len(latencies)) if latencies else None,
        "tokens_estimated_sum": sum(token_vals) if token_vals else None,
        "tokens_estimated_missing": token_missing,
        "misses_decisive": [
            r["id"] for r in decisive if r.get("label_match") is False
        ],
        "non_decisive_ids": [
            r["id"] for r in rows if r.get("decision") in NON_DECISIVE
        ],
    }
