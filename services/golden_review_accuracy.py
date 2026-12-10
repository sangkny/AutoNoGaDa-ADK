"""Golden-label review accuracy — scores only when offline labels exist."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from services.evidence_automation import EvidenceAutomationService, EvalOutcome

_DEFAULT_PACK = (
    Path(__file__).resolve().parents[1] / "fixtures" / "golden_review_labels_v1.json"
)


@dataclass
class CaseScore:
    case_id: str
    correct: bool
    expect_passed: bool
    actual_passed: bool
    expect_flags_any: list[str] = field(default_factory=list)
    expect_flags_none: list[str] = field(default_factory=list)
    actual_flags: list[str] = field(default_factory=list)
    mismatch_reasons: list[str] = field(default_factory=list)


def load_golden_pack(path: Path | None = None) -> dict[str, Any] | None:
    pack_path = path or _DEFAULT_PACK
    if not pack_path.is_file():
        return None
    data = json.loads(pack_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        return None
    if not data["cases"]:
        return None
    return data


def score_case(case: dict[str, Any], outcome: EvalOutcome) -> CaseScore:
    expect_passed = bool(case.get("expect_passed"))
    expect_any = list(case.get("expect_flags_any") or [])
    expect_none = list(case.get("expect_flags_none") or [])
    actual_flags = list(outcome.flags or [])
    reasons: list[str] = []

    if outcome.passed != expect_passed:
        reasons.append(
            f"passed expected={expect_passed} actual={outcome.passed}",
        )
    for flag in expect_any:
        if flag not in actual_flags:
            reasons.append(f"missing required flag {flag}")
    for flag in expect_none:
        if flag in actual_flags:
            reasons.append(f"unexpected flag {flag}")

    return CaseScore(
        case_id=str(case.get("id") or "unknown"),
        correct=not reasons,
        expect_passed=expect_passed,
        actual_passed=bool(outcome.passed),
        expect_flags_any=expect_any,
        expect_flags_none=expect_none,
        actual_flags=actual_flags,
        mismatch_reasons=reasons,
    )


async def measure_review_accuracy(
    svc: EvidenceAutomationService,
    *,
    pack_path: Path | None = None,
    sandbox_available: bool | None = None,
) -> dict[str, Any]:
    """Return review_accuracy from golden pack, or null metrics if pack absent.

    TypeScript cases that require sandbox are skipped when sandbox is unavailable
    and the case notes fail-closed expectation with empty CODE_SANDBOX_URL —
    they remain scored (expect fail). No scores are invented without labels.
    """
    pack = load_golden_pack(pack_path)
    if pack is None:
        return {
            "review_accuracy": None,
            "labeled_cases": 0,
            "correct_cases": 0,
            "pack_id": None,
            "pack_missing": True,
            "cases": [],
        }

    scores: list[CaseScore] = []
    for case in pack["cases"]:
        if not isinstance(case, dict):
            continue
        code = str(case.get("code") or "")
        language = str(case.get("language") or "python")
        outcome = await svc.evaluate_local(code, language)
        # Optional: if sandbox is available, TS fail-closed label may not hold.
        if (
            sandbox_available
            and language.lower() in {"typescript", "ts", "rust", "rs"}
            and case.get("id") == "ts_sandbox_required"
        ):
            # Re-label dynamically is forbidden; skip case when environment
            # contradicts the offline fail-closed assumption.
            continue
        scores.append(score_case(case, outcome))

    labeled = len(scores)
    correct = sum(1 for s in scores if s.correct)
    accuracy = round(correct / labeled, 4) if labeled else None
    return {
        "review_accuracy": accuracy,
        "labeled_cases": labeled,
        "correct_cases": correct,
        "pack_id": pack.get("pack_id") or pack.get("version"),
        "pack_missing": False,
        "cases": [
            {
                "id": s.case_id,
                "correct": s.correct,
                "expect_passed": s.expect_passed,
                "actual_passed": s.actual_passed,
                "actual_flags": s.actual_flags,
                "mismatch_reasons": s.mismatch_reasons,
            }
            for s in scores
        ],
    }
