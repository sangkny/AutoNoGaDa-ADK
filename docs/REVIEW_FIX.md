# REVIEW_FIX — POST /api/v1/pipeline/review fail-closed (Track B)

**Branch:** `fix/review-fail-closed`  
**Date:** 2026-12-13  
**Evidence ref:** SVG toolkit smoke E-68fcf9be508e (passed=true + empty llm_review on syntax-broken file)

## Root cause (Fact 4 — diagnose first)

`ReviewerAgent` lives in **shared-libraries** (`agents/reviewer.py`), mounted into ADK via compose `PYTHONPATH` (not published inside the ADK GitHub tree).

1. **Empty / non-VERDICT LLM responses default to PASS.**  
   `_parse_review()` initializes `passed = True`. If the model returns empty content, whitespace, or text without a `VERDICT:` line, the result stays PASS and `llm_review` may be empty/`raw`. No exception → `AgentResult.success` is still true.

2. **ADK ignored the combined gate.**  
   `pipeline_runner.review_code()` computed `success = review_out.passed and vr_meta.passed` for billing only, but returned **`passed: review_out.passed`** alone. Static ontology failure never forced HTTP-visible `passed=false`.

3. **Syntax errors never reach a static fail path.**  
   `CodeAnalyzer._snippet_to_payload()` catches `SyntaxError` from `ast.parse` and falls back to a generic dict, so ontology often fails for unrelated reasons (or inconsistently) while the LLM path can still report PASS.

4. **String `generated` skips Reviewer ontology step.**  
   Reviewer only runs `OntologyValidator` when `generated` is a `dict`. ADK passes raw code string → Reviewer’s internal ontology is skipped; ADK’s separate `validate_snippet` is informationally broken for modules and must not gate `passed` until fixed.

5. **LLM client / models (runtime).**  
   - Client: `LLMClient` → `LocalProvider` (OpenAI-compatible).  
   - Base URL: `LOCAL_BASE_URL` (compose: `host.docker.internal:1234/v1`; host default `http://127.0.0.1:1234/v1`). Port **1234** from `E:\Office_Automation\port_allocation.md`.  
   - Role map already uses exact LM Studio ids: `google/gemma-4-e4b` (FAST), `google/gemma-4-26b-a4b` (HEAVY). Comment strings like `HEAVY/gemma-4-26b-a4b` without `google/` are **documentation labels only**, not runtime model ids.  
   - On LLM exception: Reviewer returns `_fail(...)` → ADK already mapped to `passed=false`. The hole is **successful empty/ambiguous completions**, not exceptions.

## Decision (B)

**Fail-closed via response body (HTTP 200):**  
`passed=false` and `feedback` starts with `LLM_UNAVAILABLE:` when the LLM is not used, errors, times out, returns empty content, or yields no parsable `VERDICT`.  
Rationale: SVG toolkit can treat `passed` uniformly without special-casing 503; never return `passed=true` in those cases.

## Changes (implementation summary)

- Python `ast.parse` static gate before LLM; other languages skip static with explicit feedback note.  
- `passed = static_ok AND llm_verdict == "PASS"`.  
- `ontology_passed` / `ontology_summary` remain informational only.  
- Response adds `verdict`, `llm_used`, `model`, `static_errors`.

## Security notes (out of scope for code change)

- Dev token accounts / auth behaviour unchanged in this task.  
- No credentials committed. Report any weak default auth separately if found during smoke.

## Before / after smoke

_(filled after live smoke)_

| Case | Before (E-68fcf9be508e era) | After |
|------|----------------------------|-------|
| broken syntax | passed=true, empty llm_review | TBD |
| good add.py | mixed / ontology false noise | TBD |
| LM Studio down | risk of empty PASS | TBD |

## Golden review_accuracy

_(filled after live run of `/api/v1/pipeline/evidence/accuracy`)_
