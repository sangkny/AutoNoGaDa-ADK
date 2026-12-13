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
   - Compose default `LOCAL_HEAVY_MODEL=google/gemma-4-e4b` under-provisions HEAVY; review path now upgrades e4b→26b for this endpoint.  
   - On LLM exception: Reviewer returns `_fail(...)` → ADK maps to `passed=false` + `LLM_UNAVAILABLE:`.  
   - **Gemma 4 reasoning:** with low `max_tokens`, LM Studio returns empty `content` and fills `reasoning_content` (`finish_reason=length`). `LocalProvider` previously dropped reasoning → empty `llm_review` + `_parse_review` PASS. Fixed in shared-libraries `LocalProvider` (reasoning fallback) + `REVIEWER_RESPONSE_MAX_TOKENS` default 1024 on the review path.

## Decision (B)

**Fail-closed via response body (HTTP 200):**  
`passed=false` and `feedback` starts with `LLM_UNAVAILABLE:` when the LLM is not used, errors, times out, returns empty content, or yields no parsable `VERDICT`.  
Rationale: SVG toolkit can treat `passed` uniformly without special-casing 503; never return `passed=true` in those cases.

## Changes

| Area | Change |
|------|--------|
| `services/review_static.py` | Python `ast.parse` gate; verdict parse (incl. markdown / reasoning conclusions); tier→LM Studio id aliases |
| `services/pipeline_runner.py` | `passed = static_ok AND llm_verdict==PASS`; ontology informational; new response fields; HEAVY 26b prefer |
| `schemas/software.py` | Optional `verdict`, `llm_used`, `model`, `static_errors` |
| `shared-libraries/llm/providers/local.py` | Use `reasoning_content` when `content` empty (companion change outside ADK git tree) |
| tests | Mocked LLM suite in `tests/test_review_fail_closed.py` |

## Security notes (out of scope for code change)

- Dev token accounts / auth behaviour unchanged in this task (`developer` / `dev123` still used for local smoke).  
- No credentials committed. Weak default local auth remains a known lab risk — not altered here.

## Before / after smoke

| Case | Before (E-68fcf9be508e era) | After (2026-12-13) |
|------|----------------------------|--------------------|
| broken syntax (`def add(a, b)` missing `:`) | passed=true, empty llm_review | **passed=false**, `static_errors` with line/col, `llm_used=false`, no LLM call |
| good typed `add.py` | mixed / ontology false noise | **passed=true**, `verdict=PASS`, `llm_used=true`, `model=google/gemma-4-26b-a4b` |
| LM Studio wrong URL (`host.docker.internal:9/v1`) | risk of empty PASS | **passed=false**, `feedback` starts `LLM_UNAVAILABLE: Connection error.`, never true |

Request/response notes (live, `autonogada-api-dev:8002`):

- Good: `POST /api/v1/pipeline/review` body language=python, typed add → `passed=true`, `verdict=PASS`, `llm_used=true`.  
- Broken: SyntaxError feedback `line 1, column 14`.  
- Bad URL: compose override smoke → HTTP 200, `passed=false`, `LLM_UNAVAILABLE:`.

## Golden review_accuracy

Live `GET /api/v1/pipeline/evidence/accuracy` (evaluator=`local_fixture`, deterministic local eval — not LLM):

| Metric | Value |
|--------|-------|
| review_accuracy | **1.0** |
| labeled_cases | 4 |
| correct_cases | 4 |
| pack_id | golden_review_labels_v1 |

Provisional Owner target ≥ 0.8 — **met** on the golden pack. Note: this endpoint scores `EvidenceAutomationService.evaluate_local` (syntax/ontology/policy), independent of the LLM fail-closed gate above.
