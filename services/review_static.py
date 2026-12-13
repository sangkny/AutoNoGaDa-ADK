"""Static pre-checks for POST /pipeline/review (fail-closed Track B)."""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field


@dataclass
class StaticCheckResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    skipped: bool = False
    skip_reason: str = ""


def check_python_syntax(code: str) -> StaticCheckResult:
    try:
        ast.parse(code)
    except SyntaxError as e:
        line = e.lineno if e.lineno is not None else "?"
        col = e.offset if e.offset is not None else "?"
        msg = e.msg or "invalid syntax"
        return StaticCheckResult(
            ok=False,
            errors=[f"SyntaxError at line {line}, column {col}: {msg}"],
        )
    return StaticCheckResult(ok=True, errors=[])


def static_check(code: str, language: str) -> StaticCheckResult:
    lang = (language or "python").lower().strip()
    if lang in {"python", "py", "python3"}:
        return check_python_syntax(code)
    return StaticCheckResult(
        ok=True,
        skipped=True,
        skip_reason=f"static syntax check skipped for language={lang}",
    )


# Accept plain, markdown-bold, or mid-paragraph VERDICT lines from reasoning models.
_VERDICT_RE = re.compile(
    r"VERDICT\s*\**\s*:\s*\**\s*(PASS|FAIL)\b",
    re.IGNORECASE,
)

# Documentation / tier labels sometimes omit the LM Studio org prefix.
_TIER_MODEL_ALIASES: dict[str, str] = {
    "HEAVY/gemma-4-26b-a4b": "google/gemma-4-26b-a4b",
    "LOCAL_FAST/google/gemma-4-e4b": "google/gemma-4-e4b",
    "CONSENSUS/gemma-4-26b-a4b": "google/gemma-4-26b-a4b",
    "FAST/gemma-4-e4b": "google/gemma-4-e4b",
    "google/gemma-4-26b-a4b": "google/gemma-4-26b-a4b",
    "google/gemma-4-e4b": "google/gemma-4-e4b",
}


_VERDICT_CONCLUSION_RE = re.compile(
    r"(?:verdict\s+must\s+be|final\s+verdict(?:\s+is)?|"
    r"therefore[,\s]+the\s+verdict\s+must\s+be|"
    r"the\s+verdict\s+(?:is|must\s+be))\s*\**\s*(PASS|FAIL)\b",
    re.IGNORECASE,
)


def parse_llm_verdict(llm_review: str | None) -> str | None:
    """Return 'PASS' | 'FAIL' | None if no parsable verdict."""
    if not llm_review or not str(llm_review).strip():
        return None
    text = str(llm_review)
    m = _VERDICT_RE.search(text)
    if m:
        return m.group(1).upper()
    # Reasoning-only completions (Gemma 4) often conclude before a formal VERDICT: line.
    matches = list(_VERDICT_CONCLUSION_RE.finditer(text))
    if matches:
        return matches[-1].group(1).upper()
    return None


def resolve_tier_model(tier_or_id: str) -> str:
    """Map tier labels to exact LM Studio model ids (GET /v1/models)."""
    key = (tier_or_id or "").strip()
    if key in _TIER_MODEL_ALIASES:
        return _TIER_MODEL_ALIASES[key]
    # HEAVY/<id> or FAST/<id> without google/ → prefix google/
    m = re.match(r"^(?:HEAVY|FAST|LOCAL_FAST|CONSENSUS)/(?!google/)(.+)$", key)
    if m:
        return f"google/{m.group(1)}"
    return key
